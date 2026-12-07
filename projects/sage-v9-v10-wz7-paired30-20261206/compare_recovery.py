"""Audit recovered v9/v10 grades against frozen v4 and VLAA-GUI task rows."""

from hashlib import sha256
import json
from pathlib import Path
import sys


HERE = Path(__file__).resolve().parent
WORK = HERE.parents[1]
sys.path.insert(0, str(WORK / "SAGE_v6/experiments"))
from server_command import run


def read(path):
    return json.loads(Path(path).read_bytes())


def remote_snapshot():
    from hashlib import sha256
    import json
    from pathlib import Path

    root = Path("/data/share/lizh639/sage-v9-v10-wz7-paired30-20261206")
    tasks = json.loads((root / "tasks.json").read_bytes())
    status = json.loads((root / "status.json").read_bytes())
    account = json.loads((root / "account.json").read_bytes())
    recovery = {}
    for site, index in (("scholar", 13), ("shopping", 22)):
        directory = root / (site + "-recovery-20261206")
        completed = directory / "completed.json"
        recovery[site] = {
            "completed": json.loads(completed.read_bytes()) if completed.exists() else None,
            "arms": {},
        }
        for arm in ("v9", "v10"):
            attempt = root / arm / "test" / tasks[index]["id"] / "attempt-002"
            grade = attempt / "grade.json"
            cleanup = attempt / "cleanup-verified.json"
            recovery[site]["arms"][arm] = {
                "grade": json.loads(grade.read_bytes()) if grade.exists() else None,
                "cleanup": json.loads(cleanup.read_bytes()) if cleanup.exists() else None,
            }
    return dict(tasks=[dict(id=t["id"], sha256=sha256(json.dumps(t, sort_keys=True).encode()).hexdigest())
                       for t in tasks], status=status, account=account, recovery=recovery)


def summarize(pairs):
    return dict(paired=len(pairs), sage_full=sum(a == 1 for a, _ in pairs),
                baseline_full=sum(b == 1 for _, b in pairs),
                sage_only_full=sum(a == 1 and b != 1 for a, b in pairs),
                baseline_only_full=sum(b == 1 and a != 1 for a, b in pairs),
                both_full=sum(a == b == 1 for a, b in pairs),
                sage_average=sum(a for a, _ in pairs) / len(pairs),
                baseline_average=sum(b for _, b in pairs) / len(pairs))


def main():
    source = WORK / "SAGE_v7/audit/historical-pairing.json"
    originals = WORK / "SAGE_v7/audit/paired-source-receipts.json"
    v8 = read(WORK / "SAGE_v8/runs/wz7-frozen66-20261206/final-results.json")
    assert sha256(source.read_bytes()).hexdigest() == v8["source_sha256"]["baseline_pairing"]
    assert sha256(originals.read_bytes()).hexdigest() == v8["source_sha256"]["baseline_originals"]
    baseline = {r["task_id"]: r for r in read(source)["rows"]}
    snapshot = json.loads(run("import json\n" +
                              __import__("inspect").getsource(remote_snapshot) +
                              "\nprint(json.dumps(remote_snapshot()))", timeout=40))
    tasks = snapshot["tasks"]
    assert len(tasks) == len({t["id"] for t in tasks}) == 30
    assert all(t["id"] in baseline and t["sha256"] == baseline[t["id"]]["v4_canonical_sha256"]
               for t in tasks)
    assert snapshot["status"]["state"] == "finished"
    report = dict(task_count=30, account=snapshot["account"], source_sha256=sha256(source.read_bytes()).hexdigest(),
                  recovery={k: v["completed"] for k, v in snapshot["recovery"].items()},
                  baseline=dict(v4_full=sum(baseline[t["id"]]["v4_effective_score"] == 1 for t in tasks),
                                vlaa_graded=sum(baseline[t["id"]]["vlaa_score"] is not None for t in tasks),
                                vlaa_full=sum(baseline[t["id"]]["vlaa_score"] == 1 for t in tasks),
                                vlaa_missing=[t["id"] for t in tasks if baseline[t["id"]]["vlaa_score"] is None]),
                  arms={})
    arm_scores = {}
    for arm in ("v9", "v10"):
        old = {r["task"]: r for r in snapshot["status"]["arms"][arm]["completed"]}
        assert len(old) == 30
        scores = {tid: row["score"] for tid, row in old.items() if row["official"]}
        for site, index in (("scholar", 13), ("shopping", 22)):
            tid = tasks[index]["id"]
            rec = snapshot["recovery"][site]
            completed = rec["completed"]
            if completed is None or not completed["results"][arm]["official"]:
                continue
            grade = rec["arms"][arm]["grade"]
            cleanup = rec["arms"][arm]["cleanup"]
            assert old[tid]["official"] is False and tid not in scores
            assert grade["status"] == "graded" and grade["task_id"] == tid
            assert grade["task_sha256"] == tasks[index]["sha256"]
            assert grade["cleaned"] is True and grade["wz7_cleanup_verified"] is True
            assert cleanup["removed"] is True and type(grade["score"]) in (int, float)
            assert 0 <= grade["score"] <= 1 and grade["score"] == completed["results"][arm]["score"]
            scores[tid] = grade["score"]
        paired = {}
        for name, field in (("v4", "v4_effective_score"), ("vlaa_gui", "vlaa_score")):
            values = [(scores[t["id"]], baseline[t["id"]][field]) for t in tasks
                      if t["id"] in scores and baseline[t["id"]][field] is not None]
            paired[name] = summarize(values)
        report["arms"][arm] = dict(official=len(scores), full=sum(v == 1 for v in scores.values()),
                                   missing=[t["id"] for t in tasks if t["id"] not in scores], pairs=paired)
        arm_scores[arm] = scores
    common = [(arm_scores["v9"][t["id"]], arm_scores["v10"][t["id"]]) for t in tasks
              if t["id"] in arm_scores["v9"] and t["id"] in arm_scores["v10"]]
    report["v9_v10"] = dict(paired=len(common), v9_only_full=sum(a == 1 and b != 1 for a, b in common),
                            v10_only_full=sum(b == 1 and a != 1 for a, b in common),
                            both_full=sum(a == b == 1 for a, b in common),
                            neither_full=sum(a != 1 and b != 1 for a, b in common))
    out = HERE / "comparison-recovery.json"
    out.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(report, ensure_ascii=False))


if __name__ == "__main__":
    main()
