"""Replay the v8 Monitor log through both strict interpreters in memory on WZ7."""
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
WORK = HERE.parents[1]
sys.path.insert(0, str(WORK / "SAGE_v6/experiments"))
from server_command import run


REMOTE = r'''
import ast, json, re, sys
from collections import Counter
from hashlib import sha256
from pathlib import Path
data = json.load(sys.stdin)
root = Path("/data/share/lizh639/sage-v8-semantic-frozen66-20261206")
old_src = root / "src/sage8"
functions = {"unique_object", "object_reply", "monitor_object", "normalize_reply",
             "valid_probe", "validate_memory_monitor", "validate_monitor"}

def load_functions(sources):
    env = dict(json=json, re=re)
    picked = []
    for name, source in sources.items():
        original = ast.parse(source, filename=name)
        picked += [n for n in original.body if isinstance(n, ast.FunctionDef) and n.name in functions]
    exec(compile(ast.Module(body=picked, type_ignores=[]), "<exact protocol functions>", "exec"), env)
    return env

def apply(raw, state, code, decoder):
    try:
        packet = code[decoder](raw)
        packet = code["normalize_reply"]("monitor", packet, state)
        code["validate_memory_monitor"](packet)
        return packet
    except (ValueError, TypeError, KeyError):
        return None

sources = {name: (old_src / name).read_text() for name in ("core.py", "roles.py")}
old, new = load_functions(sources), load_functions(data["sources"])
rows = []
for case in data["cases"]:
    path = root / "test" / case["id"] / case["attempt"] / "events.jsonl"
    raw = path.read_bytes()
    assert sha256(raw).hexdigest() == case["events_sha256"]
    events = [json.loads(line) for line in raw.splitlines()]
    requests = {e["number"]: e for e in events if e["event"] == "request" and e["role"] == "monitor"}
    rejected = {e["source_request"] for e in events if e["event"] == "invalid_role_reply" and e["role"] == "monitor"}
    stats = Counter()
    fixed = []
    for e in events:
        if e["event"] != "reply" or e["role"] != "monitor":
            continue
        n = e["number"]
        state = requests[n]["state"]
        raw_reply = e["text"] if e["finish"] == "stop" else ""
        v8 = apply(raw_reply, state, old, "object_reply")
        v9 = apply(raw_reply, state, new, "monitor_object")
        assert (v8 is None) == (n in rejected), (case["id"], n)
        if v8 is not None:
            assert v9 == v8, (case["id"], n, "old success changed")
            stats["unchanged_accepted"] += 1
        elif v9 is not None:
            stats["newly_accepted"] += 1
            fixed.append(n)
        else:
            stats["unchanged_rejected"] += 1
    assert sum(stats.values()) == len(requests)
    rows.append(dict(task_id=case["id"], pair=case["pair"], events_sha256=case["events_sha256"],
                     counts=stats, newly_accepted_requests=fixed))
print(json.dumps(rows))
'''


def main():
    paired = json.loads((HERE / "paired-trajectory-audit.json").read_bytes())["rows"]
    final = json.loads((WORK / "SAGE_v8/runs/wz7-frozen66-20261206/final-results.json").read_bytes())
    attempt = {r["task"]: r["attempt"] for r in final["rows"]}
    cases = [dict(id=r["task_id"], attempt=attempt[r["task_id"]], pair=r["pair"],
                  events_sha256=r["v8"]["events_sha256"]) for r in paired]
    src = HERE.parent / "src/sage9"
    sources = {name: (src/name).read_text(encoding="utf-8") for name in ("core.py", "roles.py")}
    rows = json.loads(run(REMOTE, json.dumps(dict(cases=cases, sources=sources)), timeout=90))
    totals = sum((Counter(x["counts"]) for x in rows), Counter())
    assert sum(totals.values()) == 974 and len(rows) == 66
    changed = [x for x in rows if x["newly_accepted_requests"]]
    report = dict(source_sha256={n: sha256(s.encode()).hexdigest() for n,s in sources.items()},
                  totals=totals, affected_tasks=len(changed), affected_task_groups=Counter(x["pair"] for x in changed),
                  accepted_without_a_new_model_call=True, offline_fixed_replies=True,
                  rows=rows)
    (HERE/"monitor-protocol-replay.json").write_text(json.dumps(report, indent=2)+"\n", encoding="utf-8")
    print(json.dumps({k:v for k,v in report.items() if k != "rows"}))


if __name__ == "__main__":
    main()
