"""AFlow control loop over full GUI workflows; all author utilities remain intact."""
import json
from pathlib import Path
import re
import random
import statistics
import numpy as np
from common.budget import Budget, BudgetStop, Limits
from common.evaluator import Evaluator
from common.gui_broker import PROTOCOL
from common.isolation import validate_source
from common.model_client import ModelClient, FormatError
from common.records import ROOT, Journal, digest, load, save
from .fixtures import PracticeFixture, graph, PROMPT
from .upstream import utilities

GUI_CONTRACT = '''
GUI ADAPTATION CONTRACT (supersedes task-specific answer/code-execution examples):
Return modification / graph / prompt as JSON strings or XML tags. graph is a complete
Python module with class Workflow and async run(self, task, ctx). prompt is a module
of public prompt constants. Import prompt and operators explicitly when needed.
ctx.observe() returns actual PNG data URL + public action history. ctx.llm(role,
messages, images, response_schema) returns a JSON object. ctx.act(action) performs
exactly one legal GUI action and returns feedback and a new observation.
ctx.finish(answer=None) terminates. You may freely compose roles, local state,
conditions and bounded loops. Custom, Review and Ensemble are model operators,
not environment forks. Candidate code has no filesystem, network, terminal, DOM,
AX-tree, evaluator or hidden-answer capability. Do not encode task IDs or answers.
Use screenshot contents rather than image paths. Every actual action must consume
its returned observation. No direct model clients, credentials or hidden tool calls.
Only prompt, operators, asyncio, json and math imports are allowed. No private attrs.
Respect the author one-detail, at-most-five-changed-lines search prompt.
'''


def resolve(path):
    path = Path(path)
    return path if path.is_absolute() else ROOT / path


def manifest(path):
    data = load(resolve(path))
    if not isinstance(data, list) or not data:
        raise ValueError("Nonempty task manifest required")
    ids = []
    for task in data:
        if set(task) != {"id", "instruction"} or not isinstance(task["instruction"], str):
            raise ValueError("Public manifests contain id and instruction only")
        if not isinstance(task["id"], str) or not re.fullmatch(r"[A-Za-z0-9_-]+", task["id"]):
            raise ValueError("Unsafe task identifier")
        ids.append(task["id"])
    if len(set(ids)) != len(ids):
        raise ValueError("Duplicate tasks in manifest")
    return data


def validate_config(config, dry_run=False):
    Limits(**config["optimization_budget"])
    Limits(**config["test_budget"])
    for key in ("actions", "calls", "seconds", "observations", "history"):
        if config["episode"][key] <= 0:
            raise ValueError("Positive episode limits required")
    search = config["search"]
    if not all(type(search[k]) is int and search[k] > 0 for k in ("new_candidates", "validation_repeats", "sample", "proposal_attempts", "selection_repeats", "selection_top_k")):
        raise ValueError("Explicit positive search limits required")
    model = config["model"]
    if model["max_output_tokens"] <= 0:
        raise ValueError("Positive model output limit required")
    if model["provider"] == "mock":
        if not dry_run or config["environment"]["kind"] != "practice":
            raise ValueError("Mock mode requires --dry-run and the local practice environment")
    else:
        required = ["model", "model_snapshot", "base_url", "api_key_env", "usd_per_million_tokens", "image_token_bound"]
        if any(not model.get(key) for key in required):
            raise ValueError("Exact model snapshot, rates and provider configuration must be frozen")
        if not config.get("paid_run_authorized") or not config.get("protocol_frozen") or not config.get("independent_data_review"):
            raise ValueError("Formal run needs explicit paid-run authorization and a frozen data/protocol review")
        if config["environment"]["kind"] == "practice" or not config["environment"].get("factory"):
            raise ValueError("A trusted benchmark environment adapter must be provided")
    if config["episode"]["calls"] > config["optimization_budget"]["calls"]:
        raise ValueError("Episode call limit exceeds the entire optimization budget")


def environment_factory(config):
    if config["environment"]["kind"] == "practice":
        return None
    import importlib
    module_name, function_name = config["environment"]["factory"].split(":")
    return getattr(importlib.import_module(module_name), function_name)


def parse_proposal(raw):
    try:
        data = json.loads(raw)
    except ValueError:
        data = {}
        for key in ("modification", "graph", "prompt"):
            match = re.search(r"<" + key + r">(.*?)</" + key + r">", raw, re.S)
            if match:
                data[key] = match.group(1).strip()
    if not isinstance(data, dict) or any(not isinstance(data.get(key), str) or not data[key].strip() for key in ("modification", "graph", "prompt")):
        raise FormatError("All three modification/graph/prompt fields must be nonempty strings")
    return {key: data[key] for key in ("modification", "graph", "prompt")}


def write_candidate(directory, graph_source, prompt_source, **metadata):
    directory = Path(directory)
    directory.mkdir(parents=True, exist_ok=True)
    (directory / "graph.py").write_text(graph_source, encoding="utf-8", newline="\n")
    (directory / "prompt.py").write_text(prompt_source, encoding="utf-8", newline="\n")
    save(directory / "candidate.json", dict(**metadata, graph_sha256=digest(directory/"graph.py"), prompt_sha256=digest(directory/"prompt.py")))


def optimize(config, output, dry_run=False):
    validate_config(config, dry_run)
    opt_tasks, select_tasks = manifest(config["manifests"]["opt"]), manifest(config["manifests"]["select"])
    if {x["id"] for x in opt_tasks} & {x["id"] for x in select_tasks}:
        raise ValueError("Optimization and selection manifests overlap")
    output = Path(output).resolve()
    # An existing run is never silently resumed or replayed, particularly after an unknown request.
    output.mkdir(parents=True, exist_ok=False)
    save(output / "config.json", config)
    journal = Journal(output / "ledger.jsonl")
    budget = Budget(Limits(**config["optimization_budget"]), journal)
    model = ModelClient(config["model"], budget, journal, PracticeFixture() if dry_run else None)
    evaluator = Evaluator(config, budget, model, environment_factory(config))
    DataUtils, ExperienceUtils, ConvergenceUtils, GraphUtils = utilities()
    du, eu, cu, gu = DataUtils(str(output)), ExperienceUtils(str(output)), ConvergenceUtils(str(output)), GraphUtils(str(output))
    np.random.seed(config["seed"])
    random.seed(config["seed"])
    workflows = output / "workflows"
    workflows.mkdir()
    scores = []
    eligible = []
    stop_reason = "new_candidate_limit"
    initial = workflows / "round_1"
    initial_graph = graph(3) if dry_run else resolve(config["initial_graph"]).read_text(encoding="utf-8")
    initial_prompt = PROMPT if dry_run else resolve(config["initial_prompt"]).read_text(encoding="utf-8")
    forbidden = [t["id"] for t in opt_tasks]
    validate_source(initial_graph, initial_prompt, forbidden)
    write_candidate(initial, initial_graph, initial_prompt, round=1, parent_id=None, modification="W0 initialization", status="proposed")

    def evaluate_round(round_id):
        directory = workflows / f"round_{round_id}"
        before_tokens = budget.tokens
        result = evaluator.evaluate(directory, opt_tasks, config["search"]["validation_repeats"], directory/"optimization", "optimization")
        for repeat in range(config["search"]["validation_repeats"]):
            score = statistics.mean(x["score"] for x in result["episodes"] if x["repeat"] == repeat)
            repeat_cost = sum(x["actual_usd"] for x in result["episodes"] if x["repeat"] == repeat)
            scores.append(dict(round=round_id, score=score, avg_cost=repeat_cost/len(opt_tasks), total_cost=repeat_cost))
        du.save_results(str(workflows/"results.json"), scores)
        metadata = load(directory/"candidate.json")
        metadata.update(status="evaluated", score=result["score"], eligible=result["eligible"], actual_tokens=budget.tokens-before_tokens)
        save(directory/"candidate.json", metadata)
        # Only public behavior/error logs enter the optimizer. Evaluator/scoring internals do not.
        save(directory/"log.json", [dict(status=x["status"], error=x["error"]) for x in result["episodes"]])
        if result["eligible"]:
            eligible.append(round_id)
        return result

    try:
        evaluate_round(1)
        if not eligible:
            raise ValueError("W0 did not finish legally; inspect its recorded evaluation before searching")
        for index in range(config["search"]["new_candidates"]):
            budget.check()
            round_id = index + 2
            directory = workflows / f"round_{round_id}"
            directory.mkdir()
            response = None
            rejection = ""
            for attempt in range(config["search"]["proposal_attempts"]):
                budget.check()
                pool = [x for x in du.get_top_rounds(config["search"]["sample"]) if x["round"] in eligible]
                if not pool:
                    raise ValueError("No evaluated eligible parent in upstream top-k pool")
                parent = du.select_round(pool)  # Author code: score * 100; alpha .2, lambda .3.
                parent_prompt, parent_graph = gu.read_graph_files(parent["round"], str(workflows))
                experience = eu.load_experience()
                prompt = gu.create_graph_optimize_prompt(eu.format_experience(experience, parent["round"]),
                    parent["score"], parent_graph, parent_prompt,
                    "Custom(ctx,role), Review(ctx), Ensemble(ctx): model-only proposals; ctx.act: one GUI action", "visual GUI", du.load_log(parent["round"]))
                prompt += GUI_CONTRACT + "\nAction schema: " + json.dumps(PROTOCOL) + "\nPrevious rejection: " + rejection
                raw = model.call("optimizer", [{"role": "user", "content": prompt}], phase="optimization")
                (directory/f"raw_attempt_{attempt}.txt").write_text(raw, encoding="utf-8")
                try:
                    proposal = parse_proposal(raw)
                    validate_source(proposal["graph"], proposal["prompt"], forbidden)
                    if proposal["graph"] == parent_graph and proposal["prompt"] == parent_prompt:
                        raise FormatError("Unchanged graph and prompt")
                    if not eu.check_modification(experience, proposal["modification"], parent["round"]):
                        raise FormatError("Repeated success/failure modification for this parent")
                    response = proposal
                    break
                except (ValueError, SyntaxError) as exc:
                    rejection = type(exc).__name__ + ": " + str(exc)
                    save(directory/f"rejection_{attempt}.json", dict(reason=rejection, parent=parent))
            if response is None:
                save(directory/"candidate.json", dict(round=round_id, status="rejected", reason=rejection))
                continue
            write_candidate(directory, response["graph"], response["prompt"], round=round_id, parent_id=parent["round"],
                modification=response["modification"], status="proposed")
            save(directory/"modification.json", response)
            result = evaluate_round(round_id)
            record = eu.create_experience_data(parent, response["modification"])
            eu.update_experience(str(directory), record, result["score"])
            converged, first, last = cu.check_convergence(top_k=3)
            journal.emit("convergence_check", enabled=config["search"]["check_convergence"], converged=bool(converged), first=first, last=last)
            if converged and config["search"]["check_convergence"]:
                stop_reason = "upstream_convergence"
                break
        eu.load_experience()
        shortlist = [x for x in du.get_top_rounds(config["search"]["selection_top_k"]) if x["round"] in eligible]
        selected = []
        for item in shortlist:
            before_tokens = budget.tokens
            result = evaluator.evaluate(workflows/f"round_{item['round']}", select_tasks,
                config["search"]["selection_repeats"], output/"selection"/f"round_{item['round']}", "selection")
            if result["eligible"]:
                selected.append(dict(round=item["round"], score=result["score"], actual_tokens=budget.tokens-before_tokens))
        if not selected:
            raise ValueError("No candidate legally completed independent selection")
        selected.sort(key=lambda x: (-x["score"], x["actual_tokens"], x["round"]))
        winner = selected[0]
        save(output/"selection.json", dict(best_candidate=winner["round"], candidates=selected,
            rule="D_select mean, actual tokens, fixed candidate id", simulated=dry_run))
        save(output/"run.json", dict(status="completed", stop_reason=stop_reason, initial_evaluations=1,
            generated_candidates=len(list(workflows.glob("round_*")))-1, budget=budget.snapshot(), costs_by_phase=model.totals, best_candidate=winner["round"], simulated=dry_run))
        return output / "workflows" / f"round_{winner['round']}"
    except BaseException as exc:
        save(output/"run.json", dict(status="stopped", reason=type(exc).__name__, budget=budget.snapshot(), simulated=dry_run))
        raise
