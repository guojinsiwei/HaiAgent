"""One isolated, metered ZH learning probe over eight existing OS trajectories.

No GUI factory, evaluator, publication, or formal experiment registry is used.
Run through the existing credential loader. Preparing this file does not run it.
Example (server paths):
  python learning_probe.py ORIGINAL_OS_ROOT ZH_RUNTIME OUTPUT --execute
OUTPUT must be a new directory beneath ORIGINAL_OS_ROOT/maintenance.
"""
from __future__ import annotations

import argparse
from copy import deepcopy
from datetime import datetime, timezone
import difflib
import hashlib
import json
from pathlib import Path
import sqlite3
import sys
import time


MAX_REQUESTS = 10
LOCAL_BUDGET_CNY = 2.0


def serial(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, indent=2, allow_nan=False)


def digest(value):
    return hashlib.sha256(serial(value).encode("utf-8")).hexdigest()


def write(path, value):
    path.write_text(serial(value) + "\n", encoding="utf-8")


def read(path):
    return json.loads(path.read_text(encoding="utf-8"))


def snapshot_budget(path):
    """Read existing accounting only. Never create, reset, or change limits."""
    with sqlite3.connect(Path(path).resolve().as_uri() + "?mode=ro", uri=True) as db:
        return {
            "limits": dict(db.execute("SELECT name,amount FROM limits")),
            "by_status": [dict(status=status, count=count, charge_cny=charge)
                          for status, count, charge in db.execute(
                              "SELECT status,COUNT(*),SUM(charge) FROM calls GROUP BY status")],
        }


def frozen_inputs(root, runtime, target):
    root, runtime, target = root.resolve(), runtime.resolve(), target.resolve()
    if not target.is_relative_to(root / "maintenance"):
        raise ValueError("diagnostic output must be beneath the original OS maintenance directory")
    if target == root / "maintenance" or target.exists():
        raise FileExistsError("use a new, dedicated diagnostic output directory; never replay this probe")
    source = root / "arms/full/train/registry/registry.json"
    source_bytes = source.read_bytes()
    state = json.loads(source_bytes)
    identity = state["identity"]
    if identity["arm"] != "full":
        raise ValueError("expected the original full-arm registry")
    manifest = identity.get("task_manifest", [])
    train_order = [row["task_id"] for row in manifest if row["split"] == "train"]
    histories = state["training_trajectories"]
    ordered_ids = [task_id for task_id in train_order if task_id in histories]
    if set(ordered_ids) != set(histories) or len(ordered_ids) < 8:
        raise ValueError("need at least eight already-learned, manifest-bound training trajectories")
    latest_ids = ordered_ids[-8:]
    latest = [deepcopy(histories[task_id]) for task_id in latest_ids]
    previous = [deepcopy(histories[task_id]) for task_id in ordered_ids[:-8]]
    if any(row.get("split") != "train" or row.get("completed") is not True for row in latest + previous):
        raise ValueError("only completed training trajectories may enter this isolated probe")
    for name in ("additive/evolution.py", "additive/config.py", "additive/client.py"):
        if not (runtime / name).is_file():
            raise FileNotFoundError("incomplete ZH runtime: " + name)
    sys.path[:0] = [str(runtime), str(runtime / "yz_source")]
    from additive.config import make_config, validate_config
    from additive.graph import execution_signature

    config = make_config("full", model=identity["model"], design="solver_seed_v1")
    config["allow_live"] = True
    config["validation_tasks"] = deepcopy(identity["validation_tasks"])
    config["task_manifest"] = deepcopy(manifest)
    config["limits"] = deepcopy(identity["limits"])
    config["limits"]["max_requests"] = MAX_REQUESTS
    config["limits"]["max_seconds"] = 900
    config = validate_config(config)
    parent = state["versions"][state["active_version_id"]]
    if execution_signature(parent["graph"]) != execution_signature(config["graph"]):
        raise ValueError("original full arm has already changed Graph; inspect and explicitly redesign this G0 probe")

    target.mkdir(parents=True)
    (target / "source-registry.json").write_bytes(source_bytes)
    write(target / "input.json", {"new_trajectories": latest, "historical_trajectories": previous})
    write(target / "config.json", config)
    source_files = {path.relative_to(runtime).as_posix(): hashlib.sha256(path.read_bytes()).hexdigest()
                    for directory in (runtime / "additive", runtime / "yz_source/python")
                    for path in sorted(directory.rglob("*.py"))}
    receipt = {
        "created_at": datetime.now(timezone.utc).isoformat(),
        "source_registry": str(source), "source_registry_sha256": hashlib.sha256(source_bytes).hexdigest(),
        "source_active_version": state["active_version_id"], "runtime": str(runtime),
        "source_files": source_files, "source_files_sha256": digest(source_files),
        "input_sha256": hashlib.sha256((target / "input.json").read_bytes()).hexdigest(),
        "batch_task_ids": latest_ids, "history_task_ids": ordered_ids[:-8],
        "trajectory_sha256": {key: digest(histories[key]) for key in ordered_ids},
        "config_sha256": digest(config), "model": config["model"],
        "reasoning_effort": config["reasoning_effort"], "max_actual_requests": MAX_REQUESTS,
        "local_budget_cny": LOCAL_BUDGET_CNY, "gui_actions": 0,
        "formal_registry_changed": False, "publishes_to_experiment": False,
        "note": "Historical trajectories provide same-arm retrieval; only latest eight trigger this learning call. "
                "Source published memories/candidates are not imported. Diagnostic candidates never enter formal ZH.",
    }
    write(target / "input-receipt.json", receipt)
    return config, latest, previous, receipt


def run(root, runtime, target, execute=False):
    config, batch, history, receipt = frozen_inputs(root, runtime, target)
    root, target = root.resolve(), target.resolve()
    summary = {
        "status": "prepared", "gui_actions": 0, "actual_model_calls": 0,
        "cost_cny_including_unsettled_reservations": 0,
        "published": False, "formal_registry_changed": False,
        "receipt": str(target / "input-receipt.json"),
    }
    if not execute:
        write(target / "result.json", summary)
        return summary

    transport = read(root / "transport.json")
    # Change only this client's local budget. Shared total/bucket settings remain exact.
    transport["budget_cny"] = LOCAL_BUDGET_CNY
    if transport.get("monetary_limits_disabled"):
        raise ValueError("probe requires enforced monetary limits")
    shared_before = deepcopy(transport["shared_budget"])
    billable_output = transport.get("max_billable_output_tokens", transport["max_output_tokens"])
    reservation = (transport["max_input_tokens"] * transport["input_cny_per_million"]
                   + billable_output * transport["output_cny_per_million"]) / 1_000_000
    write(target / "budget-before.json", snapshot_budget(shared_before["path"]))
    write(target / "budget-policy.json", {
        "local_budget_cny": LOCAL_BUDGET_CNY, "maximum_request_reservation_cny": reservation,
        "shared": shared_before, "max_actual_requests": MAX_REQUESTS,
        "existing_pricing_and_reservation_bounds_unchanged": True,
    })
    if reservation > LOCAL_BUDGET_CNY:
        summary.update(status="blocked_before_request", reason="existing worst-case reservation exceeds local budget")
        write(target / "result.json", summary)
        return summary

    from additive.client import MeteredModelClient
    from additive.evolution import Registry, LearningFunction
    from additive.graph import execution_signature

    registry = Registry(target / "registry", config)
    parent = registry.current()
    if history:
        registry._add_training(history)
    client = MeteredModelClient(config, transport, target / "model")

    class AuditedClient:
        live = True
        model = client.model
        reasoning_effort = client.reasoning_effort
        count = 0

        def complete(self, role, messages):
            self.count += 1
            record = {"logical_call": self.count, "role": role, "input_sha256": digest(messages),
                      "messages": deepcopy(messages)}
            write(target / ("request-%02d.json" % self.count), record)
            try:
                response = client.complete(role, messages)
            except BaseException as exc:
                write(target / ("response-%02d.json" % self.count),
                      {"status": "failed", "error_type": type(exc).__name__, "error": str(exc)})
                raise
            write(target / ("response-%02d.json" % self.count),
                  {"status": "received", "response": response})
            return response

    start = time.monotonic()
    try:
        update = LearningFunction(config, registry, AuditedClient()).learn(batch)
        candidate_rows = []
        for candidate in registry.candidates():
            graph = candidate["version"]["graph"]
            graph_changed = execution_signature(graph) != execution_signature(parent["graph"])
            candidate_rows.append({
                "candidate_id": candidate["candidate_id"], "lane": candidate["lane"],
                "status": candidate["status"], "graph_changed": graph_changed,
                "graph": graph, "new_experience_count": len(candidate["new_experiences"]),
                "source_task_ids": candidate.get("source_task_ids", []),
                "graph_diff": list(difflib.unified_diff(serial(parent["graph"]).splitlines(),
                                      serial(graph).splitlines(), fromfile="G0", tofile="candidate", lineterm="")),
            })
        summary.update(status="completed", learning=update, candidates=candidate_rows,
                       active_version_unchanged=registry.current()["version_id"] == parent["version_id"],
                       interpretation="Generation/repair evidence only. No GUI execution, quality verification, publication, "
                                      "or formal seventh-arm experience inheritance was performed.")
    except BaseException as exc:
        summary.update(status="failed", error_type=type(exc).__name__, error=str(exc))
    finally:
        summary.update(elapsed_seconds=time.monotonic() - start,
                       actual_model_calls=client.actual_requests,
                       cost_cny_including_unsettled_reservations=client.cost,
                       history=registry.history())
        client.close()
        if transport["shared_budget"] != shared_before:
            raise RuntimeError("shared budget configuration changed unexpectedly")
        write(target / "budget-after.json", snapshot_budget(shared_before["path"]))
        write(target / "result.json", summary)
    return summary


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("original_os_root", type=Path)
    parser.add_argument("runtime", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--execute", action="store_true", help="explicitly run bounded real learning calls")
    args = parser.parse_args()
    result = run(args.original_os_root, args.runtime, args.output, execute=args.execute)
    print(json.dumps({key: value for key, value in result.items() if key not in ("history", "candidates")},
                     ensure_ascii=True), flush=True)
    sys.exit(0 if result["status"] in ("prepared", "completed") else 2)
