"""Read-only progress and paired official results for the Delta Search pilot."""

import json
from pathlib import Path
import sys

root = Path(sys.argv[1] if len(sys.argv) > 1 else Path(__file__).resolve().parent)
state = json.loads((root / "state.json").read_text())
active = set(tuple(row) for row in state["active"])
finished = {(r["task"], r["arm"]): r for r in state["finished"]}
config = json.loads((root / "config.json").read_text())
repair_path = root / "repair-state.json"
repairs = json.loads(repair_path.read_text()) if repair_path.is_file() else {}


def row(task, arm):
    repair = repairs.get(f"{task}--{arm}", {})
    match = repair.get("result") or finished.get((task, arm))
    restarting = repair.get("state") == "running"
    if restarting:
        match = {"status": "repair_running"}
    if match is None and (task, arm) not in active:
        return {"state": "queued"}
    result = dict(match or {"status": "running"})
    del result["status"]
    trial = result.get("trial")
    job = f"{task}--{arm}" + ("--verifier-cache-retry" if restarting else "")
    usage_log = (Path(trial) / "agent/deepseek-usage.jsonl" if trial else
                 next((root / "jobs" / job).glob("*/agent/deepseek-usage.jsonl"), None))
    usage = []
    if usage_log and usage_log.is_file():
        data = usage_log.read_bytes()
        # A live process may be halfway through its last append.
        complete_lines = data.split(b"\n")[:-1]
        usage = [json.loads(line) for line in complete_lines]
    known = [item["usage"] for item in usage if isinstance(item.get("usage"), dict)]
    result["state"] = (match or {}).get("status", "running")
    result["requests"] = sum(item["kind"] == "reserved" for item in usage)
    result["usage_receipts"] = len(known)
    result["responses"] = sum(item.get("done", False) for item in usage)
    result["error_http"] = [item["status"] for item in usage if (item.get("status") or 0) >= 400]
    result["tokens"] = sum(item.get("total_tokens") or (
        (item.get("prompt_tokens") or 0) + (item.get("completion_tokens") or 0)) for item in known)
    if repair.get("state") in {"queued", "running"}:
        result["state"] = "repair_" + repair["state"]
    return result


rows = {task: {arm: row(task, arm) for arm in config["arms"]} for task in config["tasks"]}
pairs = [r for r in rows.values() if all(v.get("reward") is not None for v in r.values())]
common_pass = [r for r in pairs if all(v["reward"] == 1 for v in r.values())]


def summary(pairs):
    return {
        arm: dict(passed=sum(r[arm]["reward"] == 1 for r in pairs),
                  known_tokens=sum(r[arm]["tokens"] for r in pairs),
                  requests_with_usage=sum(r[arm]["usage_receipts"] for r in pairs),
                  requests=sum(r[arm]["requests"] for r in pairs))
        for arm in config["arms"]
    }


print(json.dumps(dict(
    updated=state["updated"], completed_pairs=len(pairs), common_pass=len(common_pass),
    scored_pair_totals=summary(pairs), common_pass_totals=summary(common_pass), tasks=rows,
), ensure_ascii=False, indent=2))
