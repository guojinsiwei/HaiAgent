"""Read WZ7 v11 runtime and verified official scores."""
import inspect
import json
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1] / "SAGE_v6/experiments"))
from server_command import run


def snapshot():
    from collections import Counter
    from datetime import datetime, timezone
    from pathlib import Path
    import json

    r = Path("/data/share/lizh639/sage-v11-wz7-holdout30-20261206-no-drive")

    def read(p):
        return json.loads(p.read_bytes()) if p.is_file() else {}

    def living(p, worker_args=()):
        proc = Path("/proc") / str(p["pid"])
        try:
            stat = (proc / "stat").read_text().rsplit(")", 1)[1].split()
            args = (proc / "cmdline").read_bytes().decode().strip("\0").split("\0")
            return (stat[0] != "Z" and stat[19] == p["start"] and str(r / "runner.py") in args
                    and (not worker_args or args[-len(worker_args):] == list(worker_args)))
        except (ProcessLookupError, FileNotFoundError):
            return False

    status, launch = read(r / "status.json"), read(r / "LAUNCHED.json")
    result = dict(at=datetime.now(timezone.utc).isoformat(), state=status.get("state", "initializing"),
                  coordinator_live=living(launch) if launch else False, reason=status.get("stop_reason"),
                  hold=(r / "HOLD.json").exists(), account=read(r / "account.json"), arms={})
    for arm, s in status.get("arms", {}).items():
        workers = []
        for w in s["active"]:
            path = r / arm / "test" / w["task"] / "attempt-001"
            counts = Counter()
            last_activity = None
            events = path / "events.jsonl"
            if events.exists():
                for line in events.read_bytes().splitlines():
                    try:
                        e = json.loads(line)
                    except json.JSONDecodeError:
                        continue
                    counts[e["event"]] += 1
                    if e["event"] in ("reply", "effect"):
                        last_activity = e["at"]
            grade = read(path / "grade.json")
            workers.append(dict(index=w["index"], task=w["task"], pid=w["pid"], live=living(w, (arm, str(w["index"]))),
                                phase=read(path / "environment-status.json").get("phase"), requests=counts["request"],
                                replies=counts["reply"], gui=counts["effect"], last_activity=last_activity,
                                current_grade_status=grade.get("status")))
        finished = s["completed"]
        official = [g for g in finished if g["official"]]
        result["arms"][arm] = dict(cap=s["cap"], pending=s["pending"], graded=len(official),
            full=sum(g["score"] == 1 for g in official), mean_score=(sum(g["score"] for g in official) / len(official) if official else None), nonofficial=[g for g in finished if not g["official"]],
            live=sum(w["live"] for w in workers), actual=sum(w["live"] and w["replies"] > 0 and w["gui"] > 0 for w in workers),
            workers=workers, account=read(r / arm / "account.json"))
    return result


if __name__ == "__main__":
    result = json.loads(run(inspect.getsource(snapshot) + "\nimport json\nprint(json.dumps(snapshot()))", timeout=30))
    (HERE / "LATEST.json").write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(result, indent=2))
