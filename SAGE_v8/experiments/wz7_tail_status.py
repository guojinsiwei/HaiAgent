"""Inspect the two WZ7 tail tests and optionally export verified official grades."""
from collections import Counter
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import sys

r = Path("/data/share/lizh639/sage-v8-semantic-frozen66-20261206")
tail = r / "tail-20261206"


def read(path):
    return json.loads(path.read_bytes()) if path.is_file() else {}


def live(launch):
    if not launch:
        return False
    proc = Path("/proc") / str(launch["pid"])
    try:
        fields = (proc / "stat").read_text().rsplit(")", 1)[1].split()
        argv = (proc / "cmdline").read_bytes().split(b"\0")
        return (fields[0] != "Z" and fields[19] == launch["start"]
                and any(str(r / name).encode() in argv for name in ("wz7_tail.py", "wz7_tail_recovered.py")))
    except (FileNotFoundError, ProcessLookupError):
        return False


def case(number):
    suffix = "-recovered" if (tail / f"launch-{number}-recovered.json").exists() else ""
    launch = read(tail / f"launch-{number}{suffix}.json")
    status = read(tail / f"{number}{suffix}.json")
    task = status.get("task")
    out = r / "test" / (task or "none") / status.get("attempt", "none")
    events = Counter()
    log = out / "events.jsonl"
    if log.exists():
        for line in log.read_text().splitlines():
            try:
                events[json.loads(line)["event"]] += 1
            except json.JSONDecodeError:
                continue
    error = read(out / "setup-error.json")
    return dict(task=number, launch=launch, status=status, live=live(launch),
                phase=read(out / "environment-status.json").get("phase"),
                requests=events["request"], replies=events["reply"], gui_actions=events["effect"],
                cleaned=read(out / "cleanup-verified.json").get("removed"), setup_error=error.get("detail"))


tasks = read(r / "tasks.json")
official = []
for index, task in enumerate(tasks, 1):
    matching = []
    expected = hashlib.sha256(json.dumps(task, sort_keys=True).encode()).hexdigest()
    for path in (r / "test" / task["id"]).glob("attempt-*/grade.json"):
        g = read(path)
        if g.get("status") != "graded" or g.get("wz7_cleanup_verified") is not True:
            continue
        assert g["task_sha256"] == expected and g["task_id"] == task["id"]
        assert g["cleaned"] is True and read(path.parent / "cleanup-verified.json")["removed"] is True
        score = g["score"]
        assert type(score) in (int, float) and 0 <= score <= 1
        matching.append(dict(index=index, task=task["id"], task_sha256=expected, score=score,
                             attempt=path.parent.name, episode_status=g.get("episode_status"),
                             project_tokens=g.get("project_tokens"), assistance_tokens=g.get("assistance_tokens"),
                             total_tokens=g.get("total_tokens"), grade_sha256=hashlib.sha256(path.read_bytes()).hexdigest()))
    assert len(matching) <= 1
    official.extend(matching)

view = dict(at=datetime.now(timezone.utc).isoformat(), cases=[case(65), case(66)], graded=len(official),
            full=sum(g["score"] == 1 for g in official), account=read(r / "account.json"),
            hold=(r / "HOLD.json").exists(), network=read(tail / "network-preflight.json"))
if "--export" in sys.argv:
    assert len(official) == len(tasks) == 66 and not any(x["live"] for x in view["cases"])
    assert view["account"]["reserved"] == 0
    view["rows"] = official
print(json.dumps(view))
