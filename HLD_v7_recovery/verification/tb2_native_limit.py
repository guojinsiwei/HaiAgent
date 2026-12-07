"""Identify a native HLD limit from the two terminal journals of one trial."""
import json


def _last(path, predicate):
    last = None
    try:
        with path.open(encoding="utf-8") as stream:
            for line in stream:
                if line.strip():
                    event = json.loads(line)
                    if not isinstance(event, dict):
                        return None
                    if predicate(event):
                        last = event
    except (OSError, ValueError):
        return None
    return last


def native_limit(live, exit_valid, exit_receipt, usage, profile):
    if not exit_valid or exit_receipt.get("exit_code") != 1 or exit_receipt.get("timed_out") is not False:
        return None
    if exit_receipt.get("signal") or exit_receipt.get("stopped_by"):
        return None
    limits = (("requests", "requests_per_task", "per_task_request_limit"),
              ("tools", "tools_per_task", "per_task_tool_limit"))
    reached = [(counter, reason) for counter, key, reason in limits
               if type(usage.get(counter)) is int and type(profile.get(key)) is int
               and 0 < profile[key] <= usage[counter]]
    if not reached:
        return None
    journals = list((live / "kz").glob("*.jsonl"))
    if len(journals) != 1:
        return None
    native = _last(journals[0], lambda _: True)
    if not native or native.get("event") != "budget_exhausted":
        return None
    reported = native.get("usage")
    if not isinstance(reported, dict) or any(reported.get(k) != usage.get(k) for k in ("requests", "tools")):
        return None
    terminal = _last(live / "dsh.jsonl", lambda e: e.get("type") == "status" and e.get("phase") == "turn_end")
    reason = terminal.get("reason") if terminal else None
    if not isinstance(reason, dict) or reason.get("kind") != "blocked":
        return None
    return {"reason": reached[0][1], "source": "hld_native_budget_exhausted",
            "reached": [counter for counter, _ in reached]}
