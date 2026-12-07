"""Count requests that still carry a parsing or budget correction after a GUI effect."""
import inspect
import json
from pathlib import Path
import sys


def extract():
    from collections import Counter
    from hashlib import sha256
    import json
    from pathlib import Path

    root = Path("/data/share/lizh639/sage-v9-v10-wz7-paired30-20261206")
    tasks = json.loads((root / "tasks.json").read_bytes())
    roots = {"v9": {}, "v10": {}}
    for arm in roots:
        totals = Counter()
        rows = []
        for task in tasks:
            parent = root / arm / "test" / task["id"]
            attempts = sorted(parent.glob("attempt-*"))
            attempt = attempts[-1]
            grade = json.loads((attempt / "grade.json").read_bytes())
            assert grade["task_id"] == task["id"] and grade["status"] == "graded"
            assert grade["cleaned"] and grade["wz7_cleanup_verified"]
            events = (attempt / "events.jsonl").read_bytes()
            counts = Counter()
            last_issue = None
            step = 0
            example = None
            for line in events.splitlines():
                event = json.loads(line)
                kind = event["event"]
                if kind == "effect":
                    step += 1
                elif kind in ("invalid_action", "sequence_over_budget"):
                    last_issue = step
                elif kind == "request" and event["role"] in ("solver", "planner"):
                    counts["requests"] += 1
                    note = event["state"].get("feedback", "")
                    correction = (note.endswith("Give one unambiguous next action for the current screen.")
                                  or note.endswith("Narration alone cannot be executed.")
                                  or "The whole sequence was withheld;" in note)
                    if correction and last_issue is not None and step > last_issue:
                        counts["stale"] += 1
                        counts["stale_" + event["role"]] += 1
                        if example is None or step - last_issue > example["steps_since_error"]:
                            example = dict(role=event["role"], request=event["number"],
                                           step=step, steps_since_error=step-last_issue)
            totals.update(counts)
            rows.append(dict(task=task["id"], attempt=attempt.name, score=grade["score"],
                             counts=dict(counts), example=example, events_sha256=sha256(events).hexdigest()))
        roots[arm] = dict(counts=dict(totals), affected_tasks=sum(bool(r["example"]) for r in rows), rows=rows)
    return roots


if __name__ == "__main__":
    directory = Path(__file__).resolve().parent
    sys.path.insert(0, str(directory.parents[1] / "SAGE_v6" / "experiments"))
    from server_command import run
    remote = "import json\n" + inspect.getsource(extract) + "\nprint(json.dumps(extract()))"
    results = json.loads(run(remote, timeout=60))
    output = directory / "retry-feedback.json"
    output.write_text(json.dumps(results, indent=2) + "\n", encoding="utf-8")
    for arm, result in results.items():
        print(arm, result["counts"], result["affected_tasks"])
