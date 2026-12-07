"""Evaluate one predeclared frozen workflow; no training or publication entry.

This is an exposed historical regression campaign, separate from Study's sealed
learning/final-test protocol. It reuses the ordinary Evaluator and GUI worker.
"""
import argparse
from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait
from contextlib import contextmanager
import json
import os
from pathlib import Path
import re
from time import time

from hld_gui import Bundle, Evaluation, Usage
from hld_gui.schema import canonical, validate_dependencies
from train_osworld import Evaluator, check_stop, digest, source_digest, write


SPLIT = "frozen_regression"


def seal_plan(manifest, bundle, config, *, dataset_revision, provenance,
              max_workers=4, protected_ids=()):
    """Freeze explicit inputs in a new plan; never derive tasks from outcomes."""
    if isinstance(bundle, Bundle):
        bundle = bundle.to_dict()
    plan = dict(schema_version=1, mode=SPLIT, benchmark="OSWorldVerified",
        dataset_revision=dataset_revision, manifest=manifest, bundle=bundle, config=config,
        provenance=provenance, max_workers=max_workers, protected_ids=list(protected_ids))
    plan["pins"] = dict(source_sha256=source_digest(), config_sha256=digest(config),
                        manifest_sha256=digest(manifest), bundle_id=Bundle.from_dict(bundle).identity)
    plan["identity"] = digest(plan)
    validate_plan(plan)
    return json.loads(canonical(plan))


def validate_plan(plan):
    keys = {"schema_version", "mode", "benchmark", "dataset_revision", "manifest", "bundle",
            "config", "provenance", "max_workers", "protected_ids", "pins", "identity"}
    if not isinstance(plan, dict) or set(plan) != keys:
        raise ValueError("Unexpected frozen evaluation plan fields")
    if (plan["schema_version"] != 1 or plan["mode"] != SPLIT
            or plan["benchmark"] != "OSWorldVerified"):
        raise ValueError("Only explicit OSWorldVerified frozen regression is supported")
    if type(plan["dataset_revision"]) is not str or not plan["dataset_revision"].strip():
        raise ValueError("Dataset revision is required")
    if not isinstance(plan["config"], dict):
        raise ValueError("Host configuration must be an object")
    if type(plan["max_workers"]) is not int or not 1 <= plan["max_workers"] <= 32:
        raise ValueError("Concurrency must be bounded from 1 to 32")
    provenance = plan["provenance"]
    if not isinstance(provenance, dict) or not all(provenance.get(key) for key in (
            "workflow_source", "workflow_sha256", "evidence", "selection_rule", "exposure")):
        raise ValueError("Declare workflow source, evidence, task selection and exposure")
    if not re.fullmatch("[0-9a-f]{64}", str(provenance["workflow_sha256"])):
        raise ValueError("Workflow source needs its SHA256")
    rows, protected = plan["manifest"], plan["protected_ids"]
    if (not isinstance(rows, list) or not 1 <= len(rows) <= 369
            or not isinstance(protected, list) or any(type(t) is not str for t in protected)):
        raise ValueError("Invalid task manifest or protected task IDs")
    ids = []
    for row in rows:
        if (not isinstance(row, dict) or set(row) != {"id", "group", "task"}
                or type(row["id"]) is not str or not re.fullmatch(r"[A-Za-z0-9_-]{1,128}", row["id"])
                or type(row["group"]) is not str or not row["group"]
                or not isinstance(row["task"], dict) or row["task"].get("id") != row["id"]
                or not isinstance(row["task"].get("instruction"), str) or not row["task"]["instruction"].strip()):
            raise ValueError("Task manifest identity or payload is invalid")
        ids.append(row["id"])
    if len(ids) != len(set(ids)) or set(ids) & set(protected):
        raise ValueError("Duplicate or protected task in regression manifest")
    bundle = Bundle.from_dict(plan["bundle"])
    validate_dependencies(bundle)
    expected = dict(source_sha256=source_digest(), config_sha256=digest(plan["config"]),
                    manifest_sha256=digest(rows), bundle_id=bundle.identity)
    if plan["pins"] != expected or plan["identity"] != digest({k: v for k, v in plan.items() if k != "identity"}):
        raise ValueError("Frozen source, configuration, task payload or workflow changed")
    return bundle


@contextmanager
def controller_lock(root):
    """An OS-owned lock releases on controller exit; stale PID text grants nothing."""
    with (Path(root) / "controller.lock").open("a+", encoding="utf-8") as stream:
        try:
            if os.name == "nt":
                import msvcrt
                stream.seek(0)
                msvcrt.locking(stream.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.flock(stream.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            raise RuntimeError("Frozen evaluation controller is already running") from None
        try:
            stream.seek(0)
            stream.truncate()
            stream.write(canonical(dict(pid=os.getpid(), acquired=time())))
            stream.flush()
            yield
        finally:
            stream.seek(0)
            if os.name == "nt":
                msvcrt.locking(stream.fileno(), msvcrt.LK_UNLCK, 1)
            else:
                fcntl.flock(stream.fileno(), fcntl.LOCK_UN)


def _read(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def _case_state(case, row, plan):
    """Reconcile completed receipts only; existing uncertain work is never replayed."""
    if not case.exists():
        return dict(task_id=row["id"], state="pending", slot_held=False)
    try:
        intent = _read(case / "intent.json")
        if intent != dict(task_id=row["id"], plan_id=plan["identity"], task_sha256=digest(row)):
            raise ValueError("Case intent differs from frozen plan")
        attempts = list(case.glob("evaluations/" + SPLIT + "/" + row["id"] + "/*"))
        if len(attempts) != 1 or not attempts[0].is_dir():
            raise ValueError("Missing or ambiguous attempt")
        attempt = attempts[0]
        job, receipt, status = (_read(attempt / name) for name in ("job.json", "result.json", "status.json"))
        if (job["task"] != row["task"] or job["config"] != plan["config"]
                or job["bundle"] != plan["bundle"] or job["split"] != SPLIT
                or Path(job["output"]).resolve() != attempt.resolve()):
            raise ValueError("Worker job differs from frozen plan")
        raw = receipt["evaluation"]
        trial = Evaluation(**{**raw, "usage": Usage(**raw["usage"])})
        if (trial.task_id != row["id"] or trial.bundle_id != plan["pins"]["bundle_id"]
                or receipt.get("split") != SPLIT or status != dict(phase="finished", **receipt)):
            raise ValueError("Worker receipt identity or finished state differs")
        summary = dict(task_id=row["id"], plan_id=plan["identity"], state="finished",
            slot_held=receipt.get("cleaned") is not True, attempt=str(attempt),
            receipt_sha256=digest(receipt), receipt=receipt)
        if (case / "finished.json").exists() and _read(case / "finished.json") != summary:
            raise ValueError("Previously finalized receipt changed")
        if not (case / "finished.json").exists():
            write(case / "finished.json", summary)
        return summary
    except (ValueError, KeyError, TypeError, OSError) as exc:
        # Even an apparently empty start is not automatically safe to replay.
        state = dict(task_id=row["id"], state="quarantined", slot_held=True,
                     error=type(exc).__name__ + ":" + str(exc), no_replay=True)
        write(case / "quarantine.json", state)
        return state


def _evaluate(case, row, plan, root):
    case.mkdir(parents=True, exist_ok=False)
    write(case / "intent.json", dict(task_id=row["id"], plan_id=plan["identity"], task_sha256=digest(row)))
    try:
        evaluator = Evaluator(case, plan["config"], {row["id"]: row["task"]}, study_root=root)
        evaluator(row["id"], Bundle.from_dict(plan["bundle"]), SPLIT)
    except Exception as exc:
        write(case / "controller-error.json", dict(error=type(exc).__name__ + ":" + str(exc), no_replay=True))
    return _case_state(case, row, plan)


def summarize(plan, states, active=0):
    receipts = [s["receipt"] for s in states.values() if s["state"] == "finished"]
    valid = [r for r in receipts if r.get("cleaned") is True and Evaluation(
        **{**r["evaluation"], "usage": Usage(**r["evaluation"]["usage"])}).valid]
    successes = sum(r["evaluation"]["score"] == 1 for r in valid)
    total = len(plan["manifest"])
    def expenditure(maintenance=False):
        parts = [r.get("maintenance", {}) if maintenance else dict(
            usage=r["evaluation"]["usage"], api_calls=r.get("api_calls"),
            cached_input_tokens=r.get("cached_input_tokens")) for r in receipts]
        result = {}
        for key in ("input_tokens", "output_tokens", "api_calls", "cached_input_tokens"):
            values = [p.get("usage", {}).get(key) if key.endswith("tokens") and key != "cached_input_tokens"
                      else p.get(key) for p in parts]
            result[key + "_known_sum"] = sum(v for v in values if type(v) is int and v >= 0)
            result[key + "_unknown_cases"] = sum(type(v) is not int or v < 0 for v in values)
        return result
    return dict(plan_id=plan["identity"], mode=SPLIT, benchmark=plan["benchmark"], at=time(),
        planned=total, active=active, pending=sum(s["state"] == "pending" for s in states.values()),
        finalized=len(receipts), valid=len(valid), successes=successes, unresolved=total-len(valid),
        quarantined=sum(s["state"] == "quarantined" for s in states.values()),
        held_slots=sum(s["slot_held"] for s in states.values()),
        success_rate_valid=successes/len(valid) if valid else None,
        success_rate_bounds=[successes/total, (successes+total-len(valid))/total],
        score_sum=sum(r["evaluation"]["score"] for r in valid),
        method=expenditure(), maintenance=expenditure(True),
        unknown_attempts_without_receipt=sum(s["state"] == "quarantined" for s in states.values()),
        interpretation="Historical regression; no independent generalization or training claim")


def run(plan_path, output, *, workers=1, resume=False, max_new_cases=None):
    plan = _read(plan_path)
    validate_plan(plan)
    if type(workers) is not int or not 1 <= workers <= plan["max_workers"]:
        raise ValueError("Worker count exceeds frozen concurrency limit")
    if max_new_cases is not None and (type(max_new_cases) is not int or max_new_cases < 1):
        raise ValueError("New-case dispatch limit must be positive")
    root = Path(output).resolve()
    check_stop(root, plan_path)
    if not resume:
        root.mkdir(parents=True, exist_ok=False)
        write(root / "plan.json", plan)
    elif not root.is_dir() or _read(root / "plan.json") != plan:
        raise ValueError("Resume requires the original identical frozen plan")
    with controller_lock(root):
        # Create the shared parent before concurrent per-case mkdir calls. On
        # Windows sandbox filesystems racing recursive parent creation can fail
        # with access denied before either worker has any external effect.
        (root / "cases").mkdir(exist_ok=True)
        rows = {r["id"]: r for r in plan["manifest"]}
        states = {tid: _case_state(root / "cases" / tid, row, plan) for tid, row in rows.items()}
        pending = [tid for tid, state in states.items() if state["state"] == "pending"]
        active, stopped, launched = {}, False, 0
        with ThreadPoolExecutor(max_workers=workers) as executor:
            while pending or active:
                try:
                    check_stop(root, plan_path)
                except InterruptedError:
                    stopped = True
                held = sum(state["slot_held"] for state in states.values())
                while (pending and not stopped and len(active) + held < workers
                       and (max_new_cases is None or launched < max_new_cases)):
                    tid = pending.pop(0)
                    launched += 1
                    states[tid] = dict(task_id=tid, state="active", slot_held=False)
                    active[executor.submit(_evaluate, root / "cases" / tid, rows[tid], plan, root)] = tid
                write(root / "summary.json", summarize(plan, states, len(active)))
                if not active:
                    break
                done, _ = wait(active, timeout=5, return_when=FIRST_COMPLETED)
                for future in done:
                    tid = active.pop(future)
                    try:
                        states[tid] = future.result()
                    except Exception as exc:
                        states[tid] = dict(task_id=tid, state="quarantined", slot_held=True,
                            error=type(exc).__name__ + ":" + str(exc), no_replay=True)
        summary = summarize(plan, states)
        summary["controller_status"] = ("stopped" if stopped else "finished" if not pending else
            "paused" if max_new_cases is not None and launched >= max_new_cases else "held")
        summary.update(workers=workers, new_cases_dispatched=launched, max_new_cases=max_new_cases)
        write(root / "summary.json", summary)
        write(root / "case-status.json", states)
        return summary


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--plan", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--workers", type=int, default=1)
    parser.add_argument("--resume", action="store_true")
    parser.add_argument("--max-new-cases", type=int,
                        help="Pause dispatch after this many new cases; same frozen plan on resume")
    args = parser.parse_args()
    print(canonical(run(args.plan, args.output, workers=args.workers, resume=args.resume,
                        max_new_cases=args.max_new_cases)))
