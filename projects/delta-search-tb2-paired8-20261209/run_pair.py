"""Pin official TB2 inputs and run balanced pairs through Harbor on surf3."""

from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tomllib

ROOT = Path(__file__).resolve().parent
SURF = Path("/mnt/data3/surf3")
HIST = SURF / "tb2-delta-recuris-paired36-relaycore-20261206-surf3"
SECOND = SURF / "thld-tb2-full89-20261127/benchmarks/tb2-hld-recuris50-20261020"
TASKS = (
    "log-summary-date-ranges", "path-tracing", "circuit-fibsqrt", "make-mips-interpreter",
    "distribution-search", "query-optimize", "large-scale-text-editing", "video-processing",
)
ARMS = ("evidence_mcts", "evidence_bestfgs")
PYTHON = HIST / "venv/bin/python"
CONFIG = ROOT / "config.json"


def atomic(path, value):
    temp = path.with_suffix(".pending")
    temp.write_text(json.dumps(value, indent=2) + "\n", encoding="utf-8")
    temp.replace(path)


def digest(path):
    with path.open("rb") as file:
        return hashlib.file_digest(file, "sha256").hexdigest()


def docker_image(reference):
    return subprocess.check_output(
        ["docker", "image", "inspect", "--format={{.Id}}", reference], text=True
    ).strip()


def prepare():
    rows = {}
    for task in TASKS:
        source = next(p for p in (
            HIST / "dependencies/official/tasks" / task,
            SECOND / "dependencies/official/tasks" / task,
        ) if (p / "task.toml").is_file())
        target = ROOT / "tasks" / task
        spec = tomllib.loads((source / "task.toml").read_text())
        image = spec["environment"]["docker_image"]
        try:
            image_id = docker_image(image)
        except subprocess.CalledProcessError:
            cached = f"tb2-paired36-frozen.local/task/{task}:20251031"
            image_id = docker_image(cached)
        # Use a local immutable image tag shared by both arms and disable pulling.
        ref = f"delta-search-frozen.local/task/{task}:{image_id.removeprefix('sha256:')[:24]}"
        subprocess.run(["docker", "tag", image_id, ref], check=True)
        shutil.copytree(source, target, symlinks=True)
        config = target / "task.toml"
        config.write_text(config.read_text().replace(f'"{image}"', f'"{ref}"', 1))
        rows[task] = dict(
            original=str(source), image_id=image_id, local_image=ref,
            instruction_sha256=digest(target / "instruction.md"),
            verifier_sha256={p.relative_to(target).as_posix(): digest(p)
                             for p in sorted((target / "tests").rglob("*")) if p.is_file()},
        )
    config = dict(tasks=rows, arms=list(ARMS), source_sha256=digest(ROOT / "source.tar.gz"),
                  model="deepseek-flash", endpoint="https://api.relaycore.cn/v1/chat/completions",
                  interaction_rounds=120, tools=600, solver_seconds=7200, task_cny=50,
                  concurrency=8, repeats=1)
    atomic(CONFIG, config)
    return config


def run_trial(task, arm, config, *, offline, suffix=""):
    spec = config["tasks"][task]
    if docker_image(spec["local_image"]) != spec["image_id"]:
        raise RuntimeError(f"Image drift for {task}")
    name = f"{task}--{arm}{suffix}"
    output = ROOT / ("preflight" if offline else "jobs")
    output.mkdir(exist_ok=True)
    if (output / name).exists():
        raise FileExistsError(output / name)
    env = {key: value for key, value in os.environ.items() if "API_KEY" not in key}
    env.update(
        PYTHONPATH=os.pathsep.join(map(str, [ROOT, HIST])),
        PYTHONDONTWRITEBYTECODE="1", PAIRED_TASK=task, PAIRED_ATTEMPT_ID=name,
        DELTA_SEARCH_OFFLINE=str(int(offline)), DELTA_SEARCH_MODULE=arm,
        DELTA_SEARCH_PYTHON=str(HIST / "python-runtime.tar.gz"),
        DELTA_SEARCH_SOURCE_SHA=config["source_sha256"],
    )
    command = [
        PYTHON, ROOT / "harbor_entry.py", "run", "-p", ROOT / "tasks" / task, "-a", "agents:SearchAgent",
        "--env", "docker", "-n", "1", "-k", "1", "-r", "0", "--job-name", name, "-o", output,
    ]
    if offline:
        command += ["--disable-verification"]
    with (output / (name + ".log")).open("xb") as log:
        code = subprocess.run(command, cwd=ROOT, env=env, stdout=log, stderr=subprocess.STDOUT).returncode
    trials = list((output / name).glob("*/result.json"))
    if len(trials) != 1:
        return dict(task=task, arm=arm, status="missing_result", harbor_rc=code)
    result = json.loads(trials[0].read_text())
    folder = trials[0].parent
    agent = folder / "agent"
    verifier = result.get("verifier_result") or {}
    rewards = verifier.get("rewards") or {}
    exception = result.get("exception_info")
    installed = (agent / "installation.json").is_file()
    complete = installed and not exception and code == 0
    raw = agent / "deepseek-usage.jsonl"
    usage = [json.loads(line) for line in raw.read_text().splitlines()] if raw.is_file() else []
    settled = [row for row in usage if row["kind"] == "settled"]
    known = [row["usage"] for row in settled if isinstance(row.get("usage"), dict)]
    return dict(
        task=task, arm=arm, status="done" if complete and (offline or "reward" in rewards) else "engineering",
        harbor_rc=code, reward=rewards.get("reward"), exception=exception, trial=str(folder),
        requests=sum(row["kind"] == "reserved" for row in usage), counted_usage=len(known),
        completed_streams=sum(row.get("done", False) for row in settled),
        prompt_tokens=sum(row.get("prompt_tokens") or 0 for row in known),
        completion_tokens=sum(row.get("completion_tokens") or 0 for row in known),
    )


def main():
    if sys.argv[1:] == ["--prepare"]:
        print(json.dumps(prepare(), indent=2))
        return
    config = json.loads(CONFIG.read_text())
    if digest(ROOT / "source.tar.gz") != config["source_sha256"]:
        raise RuntimeError("Solver archive changed after preparation")
    if sys.argv[1:] == ["--preflight"]:
        offline = True
    elif sys.argv[1:] == ["--launch"]:
        offline = False
        check = json.loads((ROOT / "preflight-state.json").read_text())
        if len(check["finished"]) != 16 or any(r["status"] != "done" for r in check["finished"]):
            raise RuntimeError("Incomplete keyless preflight")
    else:
        raise SystemExit("Use --prepare, --preflight or --launch")

    from concurrent.futures import as_completed
    target = ROOT / ("preflight-state.json" if offline else "state.json")
    with (ROOT / (target.stem + ".lock")).open("x") as lock:
        lock.write(str(os.getpid()) + "\n")
    state = dict(started=datetime.now(timezone.utc).isoformat(), pid=os.getpid(), active=[], finished=[])
    def save():
        state["updated"] = datetime.now(timezone.utc).isoformat()
        atomic(target, state)
    pending = iter((task, arm) for task in TASKS for arm in ARMS)
    with ThreadPoolExecutor(max_workers=config["concurrency"]) as executor:
        active = {}
        def fill():
            for task, arm in pending:
                active[executor.submit(run_trial, task, arm, config, offline=offline)] = (task, arm)
                if len(active) == config["concurrency"]:
                    break
        fill()
        while active:
            state["active"] = list(active.values())
            save()
            for future in as_completed(active):
                task, arm = active.pop(future)
                try:
                    state["finished"].append(future.result())
                except Exception as error:
                    state["finished"].append(dict(task=task, arm=arm, status="engineering",
                                                  detail=str(error)))
                break
            fill()
        state["active"] = []
        state["done"] = True
        save()


if __name__ == "__main__":
    main()
