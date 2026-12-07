"""One isolated GEPA campaign with an immutable five-role control.

Run from a prepared Linux environment. Every GUI evaluation is a fresh child
process. Search, release validation, held-out testing and model ledgers stay apart.
"""
import argparse
from dataclasses import asdict
import hashlib
import json
import os
from pathlib import Path
import signal
import subprocess
import sys
from time import monotonic, time
from types import SimpleNamespace
from uuid import uuid4

from hld_gui import Bundle, Episode, Evaluation, Feedback, Gate, HarnessError, Limits, Proposal, Registry, Usage, learn, __version__
from hld_gui.gepa import GEPAProposer
from hld_gui.proposals import OpenAIProposer
from hld_gui.schema import canonical
from hld_gui.study import Study
from gui_host import GUIHost, RecordedClient, append
from evaluation_report import paired_report
from protocol_guard import ProtocolGuard


def write(path, value):
    path = Path(path)
    temp = path.with_suffix(path.suffix+".tmp")
    temp.write_text(json.dumps(value, ensure_ascii=False, indent=2), encoding="utf-8")
    temp.replace(path)


def sdk(config):
    from openai import OpenAI
    key = Path(config["api_key_file"]).read_text().strip()
    if not key:
        raise RuntimeError("Missing API credential")
    return OpenAI(api_key=key, base_url=config["base_url"], max_retries=0,
                  timeout=config["request_timeout"])


def digest(value):
    return hashlib.sha256(canonical(value).encode()).hexdigest()


def source_digest():
    """Pin the same host, core and evaluation implementation for both arms."""
    root = Path(__file__).resolve().parents[1]
    files = sorted([*root.joinpath("src/hld_gui").glob("*.py"),
                    *root.joinpath("experiments").glob("*.py")])
    return digest({path.relative_to(root).as_posix(): hashlib.sha256(path.read_bytes()).hexdigest()
                   for path in files})


def check_stop(*paths):
    for path in paths:
        path = Path(path).resolve()
        if any((parent / "USER-STOP").exists() for parent in (path, *path.parents)):
            raise InterruptedError("User stopped this study or its deployment")


def validate_plan(plan, study=None):
    if set(plan) != {"study_root", "study_id", "manifest", "config"}:
        raise ValueError("Prepare a sealed study; legacy campaigns cannot run protected evaluation")
    study = study or Study(plan["study_root"])
    protocol = study.protocol
    if plan["study_id"] != study.identity:
        raise ValueError("Campaign belongs to another frozen protocol")
    settings = protocol["settings"]
    if digest(plan["config"]) != settings["config_sha256"] or source_digest() != study.source_sha256:
        raise ValueError("Host/model/resource configuration or source changed after protocol freeze")
    rows = plan["manifest"]
    ids = [row["id"] for row in rows]
    if len(ids) != len(set(ids)) or any(row["task"]["id"] != row["id"] for row in rows):
        raise ValueError("Task manifest identities differ or are duplicated")
    expected = {t for split, tasks in protocol["splits"].items() if split != "test" for t in tasks}
    if set(ids) != expected or any(row["group"] != protocol["groups"][row["id"]] for row in rows):
        raise ValueError("Learning manifest must contain exactly the development-visible tasks")
    if digest(rows) != settings["training_manifest_sha256"]:
        raise ValueError("Training task payload changed after freeze")
    return study


def worker(job_path):
    from osworld_environment import NativeDesktop
    job = json.loads(Path(job_path).read_text())
    out, config, task = Path(job["output"]), job["config"], job["task"]
    bundle = Bundle.from_dict(job["bundle"])
    def stop():
        try:
            check_stop(job["campaign"], job.get("study_root", job["campaign"]))
        except InterruptedError:
            return True
        return False
    def interrupted(*_):
        raise InterruptedError("Worker stopped")
    signal.signal(signal.SIGTERM, interrupted)
    env = client = maintenance_client = transport = episode = host = guard = None
    score, status, error, finish, method_failure = None, "error", None, "initialization", None
    start = monotonic()
    try:
        env = NativeDesktop(task, out, config["infrastructure"], stop=stop)
        from desktop_env.actions import ACTION_SPACE
        transport = sdk(config)
        client = RecordedClient(transport, out / "model.jsonl")
        if config.get("protocol_guard_enabled", False):
            maintenance_client = RecordedClient(transport, out / "maintenance-model.jsonl")
            guard = ProtocolGuard(maintenance_client, config)
        host = GUIHost(env, task, env.observation, client, config, out, ACTION_SPACE,
                       protocol_guard=guard)
        episode = Episode(host, bundle, limits=Limits(config["max_calls"], config["task_seconds"]),
                          sink=lambda event: append(out / "trajectory.jsonl", event))
        write(out / "status.json", dict(phase="solving", pid=os.getpid(), task_id=task["id"]))
        finish = "step_limit"
        episode.dispatch("start")
        while not episode.closed and host.steps < config["max_steps"]:
            if stop():
                raise InterruptedError("User stopped campaign")
            if monotonic() >= episode.deadline or episode.calls >= config["max_calls"]:
                finish = "resource_limit"
                break
            segment = episode.dispatch("step")
            if segment.accepted:
                finish = "critic_accepted"
        if episode.closed:
            finish = "critic_accepted"
        write(out / "status.json", dict(phase="grading", pid=os.getpid(), finish=finish))
        score = env.score(config["grading_seconds"])
        status = "complete"
    except HarnessError as exc:
        error = exc.kind
        host_failure = (str(exc).removeprefix("ModelFailure: ")
                        if exc.kind == "host_error" and str(exc).startswith("ModelFailure: ") else None)
        # Known resource/contract exhaustion is an official scored attempt.
        # Transport uncertainty and GUI outcomes of unknown effect remain errors.
        if (exc.kind == "budget" or host_failure in {"api_call_limit", "task_deadline", "step_limit"}) and env is not None:
            try:
                score, status, error = env.score(config["grading_seconds"]), "complete", None
                finish = "resource_limit"
            except Exception as grading:
                error = "grading:"+type(grading).__name__
        elif ((host_failure in {"protocol_guard_exhausted", "role_protocol_exhausted"}
               or exc.kind == "missing_input")
              and env is not None):
            # The method exhausted its output contract, while the environment and
            # provider outcome are known. Keep it as an observed task outcome so a
            # formatting fault cannot terminate or selectively disappear from search.
            try:
                score, status, error = env.score(config["grading_seconds"]), "complete", None
                finish = (host_failure or exc.kind) + "_scored"
                method_failure = str(exc)
            except Exception as grading:
                error = "grading:" + type(grading).__name__
        else:
            append(out / "errors.jsonl", dict(kind=exc.kind, message=str(exc)))
    except BaseException as exc:
        error = type(exc).__name__
        append(out / "errors.jsonl", dict(kind=error, message=str(exc)[:1000]))
    finally:
        if env is not None:
            try:
                env.close()
            except BaseException as exc:
                status, error = "error", "cleanup:"+type(exc).__name__
        if transport is not None:
            try:
                transport.close()
            except Exception as exc:
                status, error = "error", "transport_cleanup:"+type(exc).__name__
    usage = client.usage if client else Usage(0, 0)
    cleaned = env.cleaned if env is not None else bool(
        (out / "cleanup.json").exists() and json.loads((out / "cleanup.json").read_text()).get("cleaned"))
    if not cleaned:
        status, error = "error", error or "cleanup_unverified"
    trial = Evaluation(task["id"], bundle.identity, score if status == "complete" else None,
                       usage, status, error)
    receipt = dict(evaluation=asdict(trial), split=job["split"], finish=finish, host_version=__version__,
        cleaned=cleaned, seconds=monotonic()-start, role_calls=episode.calls if episode else 0,
        api_calls=client.calls if client else 0, cached_input_tokens=client.cached_tokens if client else 0,
        gui_steps=host.steps if host else 0, pid=os.getpid(), method_failure=method_failure,
        maintenance=(guard.accounting if guard else dict(api_calls=0,
            usage=asdict(Usage(0, 0)), cached_input_tokens=0, unknown_requests=0, interventions=0)))
    write(out / "result.json", receipt)
    write(out / "status.json", dict(phase="finished", **receipt))
    return 0 if trial.valid else 2


class Evaluator:
    def __init__(self, root, config, tasks, *, study_root=None):
        self.root, self.config, self.tasks = Path(root), config, tasks
        self.study_root = Path(study_root) if study_root is not None else self.root
        self.records = []

    def __call__(self, task_id, bundle, split):
        check_stop(self.root, self.study_root)
        if task_id not in self.tasks:
            raise ValueError("Task is not available in this evaluator compartment")
        out = self.root / "evaluations" / split / task_id / uuid4().hex
        out.mkdir(parents=True)
        write(out / "job.json", dict(task=self.tasks[task_id], config=self.config,
            bundle=bundle.to_dict(), split=split, output=str(out), campaign=str(self.root),
            study_root=str(self.study_root)))
        write(self.root / "progress.json", dict(phase=split, task_id=task_id,
            bundle_id=bundle.identity, evaluation=str(out), completed=len(self.records), at=time()))
        with (out / "worker.log").open("w", encoding="utf-8") as log:
            process = subprocess.Popen([sys.executable, "-u", str(Path(__file__).resolve()),
                "--worker", str(out / "job.json")], stdout=log, stderr=subprocess.STDOUT,
                start_new_session=True)
            try:
                process.wait(timeout=self.config["worker_seconds"])
            except (subprocess.TimeoutExpired, KeyboardInterrupt):
                # Interrupt the worker's own finally first. Never replay an
                # unknown model request or relaunch an uncleaned environment.
                process.send_signal(signal.SIGINT)
                try:
                    process.wait(timeout=90)
                except subprocess.TimeoutExpired:
                    write(out / "worker-hold.json", dict(pid=process.pid,
                          reason="cleanup_did_not_finish", no_replay=True))
                    raise RuntimeError("Worker cleanup still running; inspect recorded PID")
        result_path = out / "result.json"
        if not result_path.exists():
            trial = Evaluation(task_id, bundle.identity, None, Usage(None, None), "error", "missing_worker_receipt")
            receipt = dict(evaluation=asdict(trial), split=split, cleaned=False)
        else:
            receipt = json.loads(result_path.read_text())
            raw = receipt["evaluation"]
            trial = Evaluation(**{**raw, "usage": Usage(**raw["usage"])})
        if trial.task_id != task_id or trial.bundle_id != bundle.identity or receipt.get("split", split) != split:
            trial = Evaluation(task_id, bundle.identity, None, trial.usage, "error", "identity_mismatch")
        if not receipt.get("cleaned") and trial.valid:
            trial = Evaluation(task_id, bundle.identity, None, trial.usage, "error", "cleanup_unverified")
        receipt["split"] = split
        receipt["evaluation"] = asdict(trial)
        self.records.append(dict(path=str(out), **receipt))
        append(self.root / "evaluations.jsonl", self.records[-1])
        if split != "search_train":
            # Selection and final evaluation never export trajectories to a learner.
            return trial, {}
        # Evidence selection is explicit and reproducible; complete trajectories
        # remain on disk. No screenshots, evaluator definitions or heldout tasks
        # are smuggled into the reflection prompt.
        events = []
        if (out / "trajectory.jsonl").exists():
            events = [json.loads(line) for line in (out / "trajectory.jsonl").read_text().splitlines()]
        selected = [event for event in events if event["event"] in {"selection", "handoff", "error", "skip"}]
        trace = dict(original_task=self.tasks[task_id]["instruction"],
            events=selected[-40:], source=str(out / "trajectory.jsonl"),
            total_events=len(events), selection="last 40 selection/handoff/error/skip events",
            finish=receipt.get("finish"), gui_steps=receipt.get("gui_steps"), api_calls=receipt.get("api_calls"),
            error=trial.error, attribution="unknown")
        return trial, trace


def run(config_path, output, *, recovery=None):
    raw = Path(config_path).read_bytes()
    plan = json.loads(raw)
    study = validate_plan(plan)  # Reject changed protocols before credentials or effects.
    check_stop(output, study.root)
    protocol = study.protocol
    settings, splits = protocol["settings"], protocol["splits"]
    root = Path(output).resolve()
    if recovery is None:
        root.mkdir(parents=True, exist_ok=False)
        (root / "plan.json").write_bytes(raw)
    config, manifest = plan["config"], plan["manifest"]
    tasks = {row["id"]: row["task"] for row in manifest}
    train_ids, select_ids = splits["search_train"], splits["search_selection"]
    training = [Feedback(t, {"original_task": tasks[t]["instruction"]}) for t in train_ids+select_ids]
    baseline = Registry(root / "baseline")
    parent = baseline.initialize(Bundle()) if recovery is None else baseline.pin()
    registry = Registry(root / "learned")
    if recovery is None:
        registry.initialize(parent)
        write(root / "run.json", dict(pid=os.getpid(), start=time(), config_sha256=hashlib.sha256(raw).hexdigest(),
              baseline_id=parent.identity, baseline="fixed initial five-role Bundle()", status="running"))
    evaluator = Evaluator(root, config, tasks, study_root=study.root)
    replay_trials = list(recovery['evaluations']) if recovery else []
    replay_proposals = list(recovery['proposals']) if recovery else []
    if recovery:
        evaluator.records = list(recovery['records'])
    # Open the provider lazily, after learn has claimed the one study attempt.
    client = recorded = None
    def completion(**kwargs):
        nonlocal client, recorded
        check_stop(root, study.root)
        study.claim_proposal()
        if client is None:
            client = sdk(config)
            recorded = RecordedClient(client, root / "reflection-model.jsonl")
        kwargs.setdefault("reasoning_effort", config["reasoning_effort"])
        response, _ = recorded.create(category="reflection", **kwargs)
        return response
    def search_evaluate(task_id, bundle, split):
        check_stop(root, study.root)
        if replay_trials:
            saved = replay_trials.pop(0)
            trial = Evaluation(**{**saved['trial'], 'usage': Usage(**saved['trial']['usage'])})
            if (trial.task_id, trial.bundle_id, saved['split']) != (task_id, bundle.identity, split):
                raise ValueError('Recovery replay differs from recorded task order')
            return trial, saved['trace']
        study.claim_evaluation(task_id, bundle.identity, split)
        try:
            trial, trace = evaluator(task_id, bundle, split)
        except Exception as exc:
            measured = getattr(exc, "usage", None)
            trial = Evaluation(task_id, bundle.identity, None,
                measured if isinstance(measured, Usage) else Usage(None, None), "error", type(exc).__name__)
            trace = {}
        study.record_evaluation(trial, split)
        return trial, trace
    proxy = SimpleNamespace(max_retries=0, chat=SimpleNamespace(completions=SimpleNamespace(create=completion)))
    try:
        model_proposer = OpenAIProposer(proxy, model=config["model"],
            max_tokens=config["proposal_max_tokens"], timeout=config["request_timeout"])
        def propose(state):
            if replay_proposals:
                saved = replay_proposals.pop(0)
                if replay_trials:
                    raise ValueError('Historical reflection occurred before replay was complete')
                return Proposal(saved['candidate'], saved['hypothesis'], Usage(**saved['usage']))
            return model_proposer(state)
        allowance = settings['max_search_evaluations'] - (recovery.get('excluded_attempts', 0) if recovery else 0)
        proposer = GEPAProposer(propose, search_evaluate,
            training_ids=train_ids, selection_ids=select_ids,
            max_evaluations=allowance, max_proposals=settings["max_proposals"],
            minibatch_size=settings["minibatch_size"], seed=settings["seed"],
            out=root / (recovery['search_dir'] if recovery else "search"),
            require_full_coverage=settings.get("require_full_coverage", False))
        result = learn(parent, training, splits["development"], splits["confirmation"],
            proposer, lambda *args: evaluator(*args)[0], gate=Gate(**settings["gate"]),
            heldout_ids=splits["test"], task_groups=protocol["groups"],
            out=root / (recovery['learning_dir'] if recovery else "learning"), study=study)
        published = registry.publish(result, expected_parent=parent.identity) if result.approved else parent
        write(root / (recovery['result_file'] if recovery else "training-result.json"), dict(approved=result.approved, reason=result.reason,
            baseline_id=parent.identity, deployed_id=published.identity, accounting=result.to_dict()["accounting"]))
        search_trials = result.search.trials if result.search else ()
        write(root / "coverage.json", dict(training_pool=len(train_ids)+len(select_ids),
            actual_search_tasks=len({t.task_id for t in search_trials}),
            actual_search_families=len({protocol["groups"][t.task_id] for t in search_trials}),
            search_evaluations=len(search_trials),
            actual_training_tasks=len({t.task_id for t in search_trials if t.task_id in train_ids}),
            actual_selection_tasks=len({t.task_id for t in search_trials if t.task_id in select_ids})))
        write(root / "progress.json", dict(phase="trained_waiting_separate_test",
            reason=result.reason, completed=len(evaluator.records), at=time()))
        return 0 if result.approved else 2
    finally:
        if client is not None:
            client.close()


def final_test(config_path, trained_run, task_file, output):
    """Consume a sealed test once, with no path back to proposals or publication."""
    plan = json.loads(Path(config_path).read_bytes())
    study = validate_plan(plan)
    check_stop(output, study.root, trained_run)
    protocol = study.protocol
    settings, ids = protocol["settings"], protocol["splits"]["test"]
    # Eligibility is checked before even loading task contents.
    if study.test_status == "unverified":
        raise ValueError("Holdout history is unverified; independent test is not admitted")
    baseline = Registry(Path(trained_run) / "baseline").pin()
    candidate = Registry(Path(trained_run) / "learned").pin()
    study.check_test(baseline.identity, candidate.identity, digest(plan["config"]), source_digest())
    rows = json.loads(Path(task_file).read_bytes())
    if digest(rows) != settings["test_manifest_sha256"] or {r["id"] for r in rows} != set(ids):
        raise ValueError("Sealed test payload differs from the predeclared commitment")
    if len(rows) != len(ids) or any(r["task"]["id"] != r["id"]
            or r["group"] != protocol["groups"][r["id"]] for r in rows):
        raise ValueError("Sealed test identities or families differ")
    root = Path(output).resolve()
    root.mkdir(parents=True, exist_ok=False)
    study.begin_test(baseline.identity, candidate.identity, digest(plan["config"]), source_digest())
    write(root / "commitment.json", dict(study_id=study.identity, baseline_id=baseline.identity,
        candidate_id=candidate.identity, test_status=study.test_status,
        analysis=protocol["analysis"], no_test_selection=True))
    evaluator = Evaluator(root, plan["config"], {r["id"]: r["task"] for r in rows}, study_root=study.root)
    failure = None
    try:
        for index, task_id in enumerate(ids):
            arms = [("baseline_test", baseline), ("learned_test", candidate)]
            if index % 2:
                arms.reverse()
            for split, bundle in arms:
                check_stop(root, study.root)
                study.claim_evaluation(task_id, bundle.identity, split)
                trial, _ = evaluator(task_id, bundle, split)
                study.record_evaluation(trial, split)
                if not trial.valid:
                    failure = trial.error or "invalid_evaluation"
                    break
            if failure:
                break
    except (Exception, KeyboardInterrupt) as exc:
        failure = type(exc).__name__
    report = paired_report(evaluator.records, ids, protocol["groups"],
        baseline_id=baseline.identity, candidate_id=candidate.identity,
        seed=protocol["analysis"]["bootstrap_seed"], samples=protocol["analysis"]["bootstrap_samples"])
    report.update(study_id=study.identity, test_status=study.test_status, error=failure,
        complete=report["unresolved"] == 0,
        candidate_changed=candidate.identity != baseline.identity,
        inference_scope="historical_regression" if study.test_status == "regression" else "audited_holdout")
    write(root / "report.json", report)
    study.finish_test(report)
    return 2 if failure else 0


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path)
    parser.add_argument("--output", type=Path)
    parser.add_argument("--worker", type=Path)
    parser.add_argument("--test-tasks", type=Path, help="Sealed payload; only for separate final evaluation")
    parser.add_argument("--trained-run", type=Path)
    args = parser.parse_args()
    if args.worker:
        sys.exit(worker(args.worker))
    if not args.config or not args.output:
        parser.error("--config and --output are required")
    if args.test_tasks or args.trained_run:
        if not args.test_tasks or not args.trained_run:
            parser.error("Final evaluation requires both --test-tasks and --trained-run")
        sys.exit(final_test(args.config, args.trained_run, args.test_tasks, args.output))
    sys.exit(run(args.config, args.output))
