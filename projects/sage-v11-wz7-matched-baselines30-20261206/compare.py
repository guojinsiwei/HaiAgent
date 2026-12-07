"""Verify exact task joins and compare official scores on WZ7."""
from hashlib import sha256
import json
import math
from pathlib import Path


def snapshot(root):
    def read(path):
        return json.loads(path.read_bytes())

    def valid_number(value):
        return type(value) in (int, float) and math.isfinite(value) and 0 <= value <= 1

    tasks_raw = (root / "tasks.json").read_bytes()
    assert sha256(tasks_raw).hexdigest() == read(root / "STAGED.json")["task_sha256"]
    tasks = json.loads(tasks_raw)
    original = read(root / "v11-scores.json")
    assert len(tasks) == len(original) == 30
    status = read(root / "status.json")
    rows = []
    results = {arm: {r["index"]: r for r in a["completed"]} for arm, a in status["arms"].items()}
    recovery = root / "scoring-recovery/completed.json"
    progress = root / "scoring-recovery/progress.json"
    recovery_source = recovery if recovery.is_file() else progress
    if recovery_source.is_file():
        for row in read(recovery_source)["completed"]:
            prior = results["vlaa_gui"][row["index"]]
            assert prior["task"] == row["task"] and not prior["official"]
            results["vlaa_gui"][row["index"]] = row
    for i, (task, v11) in enumerate(zip(tasks, original)):
        tid = task["id"]
        digest = sha256(json.dumps(task, sort_keys=True).encode()).hexdigest()
        assert tid == v11["task"] and digest == v11["task_sha256"] and valid_number(v11["score"])
        row = dict(index=i, task=tid, task_sha256=digest, v11=v11["score"])
        for arm, completed in results.items():
            row[arm] = None
            row[arm + "_status"] = completed.get(i, {}).get("status")
            if i not in completed or not completed[i]["official"]:
                continue
            case = root / arm / "test" / tid / completed[i].get("attempt", "attempt-001")
            grade = read(case / "grade.json")
            assert completed[i]["task"] == grade["task_id"] == tid
            assert grade["task_sha256"] == digest and grade["status"] == "graded"
            assert grade["wz7_cleanup_verified"] and read(case / "cleanup-verified.json")["removed"]
            assert grade["score"] == completed[i]["score"] and valid_number(grade["score"])
            row[arm] = grade["score"]
        rows.append(row)

    def summary(scores):
        return dict(graded=len(scores), full=sum(x == 1 for x in scores),
                    average=sum(scores) / len(scores) if scores else None)

    def paired(arm):
        pairs = [(row["v11"], row[arm]) for row in rows if row[arm] is not None]
        x = sum(a == 1 and b != 1 for a, b in pairs)
        y = sum(b == 1 and a != 1 for a, b in pairs)
        p = min(1.0, 2 * sum(math.comb(x+y, i) for i in range(min(x, y)+1)) / 2**(x+y))
        return dict(paired=len(pairs), v11=summary([a for a, _ in pairs]), baseline=summary([b for _, b in pairs]),
                    v11_only_full=x, baseline_only_full=y, both_full=sum(a == b == 1 for a, b in pairs),
                    v11_higher=sum(a > b for a, b in pairs), baseline_higher=sum(b > a for a, b in pairs),
                    mcnemar_exact_p=p if pairs else None)

    return dict(state=status["state"], stop_reason=status.get("stop_reason"), account=read(root / "account.json"),
                scoring_recovery="finished" if recovery.is_file() else ("running" if progress.is_file() else None),
                summaries={arm: summary([row[arm] for row in rows if row[arm] is not None])
                           for arm in ("v11", "v4", "vlaa_gui")},
                pairs={arm: paired(arm) for arm in ("v4", "vlaa_gui")}, rows=rows)


if __name__ == "__main__":
    print(json.dumps(snapshot(Path(__file__).resolve().parent), indent=2))
