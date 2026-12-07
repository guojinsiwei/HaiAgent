"""Read the frozen v8 campaign's native evidence without printing task data or credentials."""
from collections import Counter
from datetime import datetime, timezone
import json
from pathlib import Path

r = Path("/data/share/lizh639/sage-v8-semantic-frozen66-20261206")
def read(p):
    return json.loads(p.read_text()) if p.is_file() else {}
def alive(pid, start):
    if not pid:
        return False
    proc = Path("/proc") / str(pid)
    try:
        return (proc / "stat").read_text().split()[21] == start and str(r / "wz7_frozen.py").encode() in (proc / "cmdline").read_bytes()
    except FileNotFoundError:
        return False
s = read(r / "status.json")
launch = read(r / "BUDGET40.json") or read(r / "PARALLEL8.json") or read(r / "RESUMED.json") or read(r / "LAUNCHED.json")


def worker(receipt):
    d = r / "test" / receipt["task"] / receipt.get("attempt", "attempt-001")
    events = Counter()
    semantic = 0
    last_effect = None
    if (d / "events.jsonl").exists():
        for line in (d / "events.jsonl").read_text().splitlines():
            try:
                row = json.loads(line)
            except json.JSONDecodeError:
                continue
            events[row["event"]] += 1
            if row["event"] == "effect":
                last_effect = row["at"]
            if row["event"] == "request" and "episode_memory" in row.get("state", {}):
                semantic += 1
    return dict(**receipt, live=alive(receipt.get("pid"), receipt.get("start")),
                phase=read(d / "environment-status.json").get("phase"),
                events=events, semantic_requests=semantic, last_effect=last_effect,
                grade_status=read(d / "grade.json").get("status"), setup_error=read(d / "setup-error.json"))


active = [worker(receipt) for receipt in s.get("active", [s] if "task" in s else [])]
grades = [read(p) for p in (r / "test").glob("*/attempt-*/grade.json")]
official = [g for g in grades if g.get("status") == "graded" and g.get("wz7_cleanup_verified")]
exit_receipt = read(r / "exit.json")
if len({g["task_id"] for g in official}) == len(official) == len(read(r / "tasks.json")) == 66:
    s = dict(state="completed", tasks=66, pending=0, active=[])
    active = []
    exit_receipt = {}
print(json.dumps(dict(at=datetime.now(timezone.utc).isoformat(), launch=launch, status=s,
    transition=read(r / "budget40-transition/state.json") or read(r / "parallel8-transition/state.json"),
    token_limit=read(r / "grant.json").get("tokens"),
    effective_grant=read(r / "budget40-transition/EFFECTIVE-GRANT.json"),
    coordinator_live=alive(launch.get("pid"),launch.get("start")),
    workers_live=sum(w["live"] for w in active),
    workers_with_actions=sum(w["live"] and w["events"]["reply"] > 0 and w["events"]["effect"] > 0 for w in active),
    workers=active,
    account=read(r/"account.json"), exit=exit_receipt, hold=(r/"HOLD.json").exists(),
    graded=len(official),full=sum(x["score"]==1 for x in official)),indent=2))
