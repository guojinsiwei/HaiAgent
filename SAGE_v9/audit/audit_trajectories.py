"""Build the compact per-task v4/v8 trace audit. Needs read-only WZ7 access."""
from collections import Counter
import json
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
WORK = HERE.parents[1]
sys.path.insert(0, str(WORK / "SAGE_v6/experiments"))
from server_command import run


def main():
    previous = json.loads((WORK / "SAGE_v7/audit/historical-pairing.json").read_text())["rows"]
    final = json.loads((WORK / "SAGE_v8/runs/wz7-frozen66-20261206/final-results.json").read_text())
    root = "/data/share/lizh639/sage-v8-semantic-frozen66-20261206/test"
    v4 = {r["task_id"]: r for r in previous}
    jobs = []
    for row in final["rows"]:
        old = v4[row["task"]]
        jobs.append(dict(task_id=row["task"], v4_path=old["v4_grade_path"], v4_sha256=old["v4_grade_sha256"],
                         v8_path=f"{root}/{row['task']}/{row['attempt']}/grade.json", v8_sha256=row["grade_sha256"]))
    assert len(set(x["task_id"] for x in jobs)) == len(jobs) == 66
    rows = json.loads(run((HERE / "extract_events.py").read_text(), json.dumps(jobs), timeout=100))
    counts = Counter()
    for r in rows:
        a, b = (r[k]["score"] == 1 for k in ("v4", "v8"))
        r["pair"] = "both" if a and b else "v4_only" if a else "v8_only" if b else "neither"
        counts[r["pair"]] += 1
    assert counts == dict(both=23, v4_only=13, v8_only=8, neither=22)
    packet = dict(action_effects_columns=["kind", "exact_arguments_alias", "before_frame_alias",
                                          "after_frame_alias", "runtime_stalled"],
                  recurrence_columns=["current_step", "prior_step", "kind", "before_frame_alias", "unchanged_bytes"],
                  problems_columns=["completed_actions", "event", "role", "reason_prefix"],
                  solver_memory_columns=["completed_actions", "probe_count", "failure_count", "recent_count"],
                  alias_scope="Integer aliases are local to a single trajectory. Frame aliases match exact hashes.",
                  rows=rows)
    (HERE / "paired-trajectory-audit.json").write_text(json.dumps(packet, separators=(",", ":"))+"\n",
                                                       encoding="utf-8")
    print(dict(counts))


if __name__ == "__main__":
    main()
