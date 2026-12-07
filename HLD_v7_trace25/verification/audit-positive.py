"""Read archived TB2 traces for the 18 jointly passing tasks; writes JSON to stdout."""
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
import sys


ROOT = Path(sys.argv[1])
TOKEN_KEYS = ("inputTokens", "outputTokens", "cacheReadTokens", "cacheWriteTokens")


def read(path):
    return json.loads(path.read_bytes())


def events(paths):
    for path in paths:
        with path.open(encoding="utf-8") as stream:
            for line in stream:
                if line.strip():
                    yield json.loads(line)


def audit(trial):
    live = trial / "agent/live"
    usage = read(live / "shared-state.json")
    score = read(trial / "result.json")["verifier_result"]["rewards"]["reward"]
    assert score == 1
    journals = sorted((live / "kz").glob("*.jsonl"))
    assert journals
    counts = Counter()
    decisions = Counter()
    gates = Counter()
    triggers = Counter()
    first = None
    for event in events(journals):
        name = event["event"]
        counts[name] += 1
        if name == "completion_review":
            decisions[(event.get("critic") or {}).get("decision", "?")] += 1
        if name == "gate":
            gates[(event.get("decision") or {}).get("reason", "?")] += 1
        if name == "semantic_replan_queued":
            triggers[(event.get("trigger") or {}).get("kind", "?")] += 1
        if name == "completion_intent" and (first is None or event["time"] < first):
            first = event["time"]
    roles = Counter()
    tools = Counter()
    before_count = 0
    cmds = Counter()
    for event in events([live / "shared.jsonl"]):
        if event["event"] == "request":
            roles[event["role"]] += 1
            before_count += first is None or event["time"] < first
        if event["event"] == "tool":
            tools[event["name"]] += 1
    for event in events([live / "dsh.jsonl"]):
        if event.get("type") == "tool_call":
            command = (event.get("input") or {}).get("command")
            if isinstance(command, str):
                cmds[command.strip()] += 1
    return dict(trial=str(trial), known_tokens=sum(usage[k] for k in TOKEN_KEYS),
                unknown=usage["unknownUsageRequests"], provider_calls=usage["requests"], roles=dict(roles),
                tools=dict(tools), logged_requests=sum(roles.values()), pre_intent_requests=before_count,
                post_intent_requests=sum(roles.values()) - before_count if first else None,
                intents=counts["completion_intent"], switches=counts["semantic_route_switched"],
                review=dict(decisions), critic_unavailable=counts["critic_unavailable"], replans=dict(triggers),
                denied_or_other_gates={k:v for k,v in gates.items() if k not in ("semantic_route_action", "reconnaissance")},
                exact_repeated_shell_commands=sum(n-1 for n in cmds.values()), shell_commands=sum(cmds.values()))


def main():
    recorded = {x["name"]:x["baseline"] for x in read(ROOT/"historical-control.json")["tasks"]}
    result = {}
    for row in read(ROOT/"health.json")["rows"]:
        task = row["task"]
        r = row.get("result", {})
        if r.get("reward") != 1 or recorded[task]["reward"] != 1:
            continue
        old = Path(recorded[task]["trial"])
        assert sha256((old/"agent/live/shared-state.json").read_bytes()).hexdigest() == recorded[task]["usage_sha256"]
        assert sha256((old/"result.json").read_bytes()).hexdigest() == recorded[task]["result_sha256"]
        result[task] = dict(v7=audit(old), new=audit(Path(r["trial"])), clean=r["engineering_clean"],
                            provider=r["provider"]["kind"], provider_reason=r["provider"].get("reason"),
                            guard_match=recorded[task]["latest_provider_guard"])
    assert len(result) == 18
    print(json.dumps(result, separators=(",", ":")))


if __name__ == "__main__":
    main()
