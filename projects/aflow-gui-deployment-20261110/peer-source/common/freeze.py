"""Freeze the independently selected workflow; evaluation cannot invoke search."""
from pathlib import Path
import importlib.metadata
import re
import shutil
import sys
from .budget import Budget, Limits
from .evaluator import Evaluator
from .gui_broker import PROTOCOL
from .model_client import ModelClient
from .records import ROOT, Journal, digest, load, save


def freeze(candidate, destination):
    candidate, destination = Path(candidate).resolve(), Path(destination).resolve()
    run_root = candidate.parent.parent
    result = load(run_root / "run.json")
    selection = load(run_root / "selection.json")
    metadata = load(candidate / "candidate.json")
    if result["status"] != "completed" or selection["best_candidate"] != metadata["round"] or not metadata["eligible"]:
        raise ValueError("Freeze requires the evaluated winner of completed independent selection")
    for name in ("graph.py", "prompt.py"):
        if digest(candidate/name) != metadata[name.split(".")[0] + "_sha256"]:
            raise ValueError("Candidate source changed after evaluation")
    destination.mkdir(parents=True, exist_ok=False)
    for name in ("graph.py", "prompt.py", "candidate.json"):
        shutil.copy2(candidate/name, destination/name)
    config = load(run_root/"config.json")
    save(destination/"config.json", config)
    save(destination/"action-protocol.json", PROTOCOL)
    shutil.copy2(ROOT/"requirements.lock", destination/"requirements.lock")
    files = {name: digest(destination/name) for name in ("graph.py", "prompt.py", "candidate.json", "config.json", "action-protocol.json", "requirements.lock")}
    runtime = {}
    for directory in (ROOT/"common", ROOT/"adapters/aflow_gui"):
        for path in sorted(directory.glob("*.py")):
            runtime[path.relative_to(ROOT).as_posix()] = digest(path)
    runtime["upstream-lock.json"] = digest(ROOT/"upstream-lock.json")
    runtime["requirements.lock"] = digest(ROOT/"requirements.lock")
    dependencies = {}
    for name, version in re.findall(r"^([A-Za-z0-9_.-]+)==([^\s\\]+)", (ROOT/"requirements.lock").read_text(), re.M):
        installed = importlib.metadata.version(name)
        if installed != version:
            raise ValueError("Installed dependency differs from lock: " + name)
        dependencies[name] = version
    manifests = {name: dict(path=path, sha256=digest(ROOT/path)) for name,path in config["manifests"].items()}
    # Hashing the test input does not load its tasks into optimizer messages.
    save(destination/"frozen.json", dict(version=1, files=files, runtime=runtime, manifests=manifests,
        model=config["model"], dependencies=dependencies, python=sys.version, python_major_minor=list(sys.version_info[:2]),
        simulated=result["simulated"], best_candidate=metadata["round"], upstream=load(ROOT/"upstream-lock.json")["commit"]))
    return destination


def verify_frozen(directory):
    directory = Path(directory).resolve()
    frozen = load(directory/"frozen.json")
    for name,sha in frozen["files"].items():
        if digest(directory/name) != sha:
            raise ValueError("Frozen artifact modified: " + name)
    for name,sha in frozen["runtime"].items():
        if digest(ROOT/name) != sha:
            raise ValueError("Frozen runtime modified: " + name)
    for name,version in frozen["dependencies"].items():
        if importlib.metadata.version(name) != version:
            raise ValueError("Frozen installed dependency differs: " + name)
    for entry in frozen["manifests"].values():
        if digest(ROOT/entry["path"]) != entry["sha256"]:
            raise ValueError("Frozen manifest modified: " + entry["path"])
    if list(sys.version_info[:2]) != frozen["python_major_minor"]:
        raise ValueError("Python major/minor differs from frozen runtime")
    return frozen


def evaluate_frozen(directory, manifest_path, output):
    # Deliberately no search import/call on this path beyond input validation/helpers.
    from adapters.aflow_gui.search import manifest, validate_config, environment_factory, resolve
    from adapters.aflow_gui.fixtures import PracticeFixture
    directory = Path(directory).resolve()
    frozen = verify_frozen(directory)
    config = load(directory/"config.json")
    validate_config(config, dry_run=frozen["simulated"])
    if digest(resolve(manifest_path)) != frozen["manifests"]["test"]["sha256"]:
        raise ValueError("Test manifest differs from the frozen input")
    tasks = manifest(manifest_path)
    dev_ids = {x["id"] for name in ("opt", "select") for x in manifest(config["manifests"][name])}
    if dev_ids & {x["id"] for x in tasks}:
        raise ValueError("Frozen test tasks overlap optimization/selection tasks")
    output = Path(output)
    output.mkdir(parents=True, exist_ok=False)
    journal = Journal(output/"test-ledger.jsonl")
    budget = Budget(Limits(**config["test_budget"]), journal)
    model = ModelClient(config["model"], budget, journal, PracticeFixture() if frozen["simulated"] else None)
    evaluator = Evaluator(config, budget, model, environment_factory(config))
    result = evaluator.evaluate(directory, tasks, 1, output/"episodes", "test")
    # Test scores are evaluator outputs only; search history/experience is not updated.
    save(output/"test-result.json", dict(**result, budget=budget.snapshot(), costs_by_phase=model.totals,
        simulated=frozen["simulated"], official_benchmark_result=False if frozen["simulated"] else None))
    return result
