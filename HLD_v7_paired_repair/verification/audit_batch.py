"""Summarize the two archived arms without rerunning a solver or verifier."""
import argparse
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
import re


def trace_rows(path):
    with path.open(encoding="utf-8") as stream:
        return [json.loads(line) for line in stream if line.strip()]


def checksum(path):
    return sha256(path.read_bytes()).hexdigest()


def audit_trial(result_path):
    trial = result_path.parent
    live = trial / "agent/live"
    state_path = live / "shared-state.json"
    usage = json.loads(state_path.read_bytes())
    result = json.loads(result_path.read_bytes())
    journals = sorted((live / "kz").glob("*.jsonl"))
    if not journals:
        raise ValueError(f"No solver journal in {trial}")
    events = [event for journal in journals for event in trace_rows(journal)]
    events.sort(key=lambda event: event["time"])
    counts = Counter(event["event"] for event in events)
    requests = [row for row in trace_rows(live / "shared.jsonl") if row["event"] == "request"]
    intent = next((event["time"] for event in events if event["event"] == "completion_intent"), None)
    stdout = trial / "verifier/test-stdout.txt"
    summary = next(line.strip("= ") for line in reversed(stdout.read_text(encoding="utf-8").splitlines())
                   if re.match(r"^=+\s+\d+ (?:passed|failed)", line))
    arm, task = trial.parent.name.split("-hld-", 1)[1].split("-", 1)
    return task, arm, {
        "trial": trial.name,
        "reward": result["verifier_result"]["rewards"]["reward"],
        "official_tests": summary,
        "provider_calls": usage["requests"],
        "known_tokens": sum(usage[key] for key in ("inputTokens", "outputTokens", "cacheReadTokens", "cacheWriteTokens")),
        "unknown_usage_requests": usage["unknownUsageRequests"],
        "terminal_receipts": sum(event["event"] == "outcome" and bool(event.get("evidence")) for event in events),
        "outcomes_without_receipt": sum(event["event"] == "outcome" and not event.get("evidence") for event in events),
        "semantic_switches": counts["semantic_route_switched"],
        "first_submission": intent,
        "logical_calls_after_first_submission": sum(row["time"] >= intent for row in requests) if intent else None,
        "review_decisions": dict(Counter(event["critic"]["decision"] for event in events if event["event"] == "completion_review")),
        "review_errors": dict(Counter(event["error"] for event in events if event["event"] == "critic_unavailable")),
        "sha256": {path.relative_to(trial).as_posix(): checksum(path)
                   for path in [result_path, state_path, stdout, live / "shared.jsonl", live / "dsh.jsonl", *journals]},
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path, help="Directory containing the original jobs/ tree")
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    pairs = {}
    for path in sorted(args.archive.glob("jobs/*/*/result.json")):
        task, arm, row = audit_trial(path)
        pair = pairs.setdefault(task, {})
        if arm in pair:
            raise ValueError(f"Duplicate trial for {task}/{arm}")
        pair[arm] = row
    if len(pairs) != 10 or any(set(pair) != {"old", "new"} for pair in pairs.values()):
        raise ValueError("Expected ten uniquely paired terminal tasks")
    output = {"campaign": "iteration-paired10-4322b7a736c3-c631eb8533e1-quota-retry1", "pairs": pairs}
    args.output.write_text(json.dumps(output, indent=2) + "\n", encoding="utf-8")
