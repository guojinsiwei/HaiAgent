"""Join native v8 grades to the verified frozen historical baselines."""
from hashlib import sha256
import json
from pathlib import Path
import sys

WORK = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(WORK / "SAGE_v6/experiments"))
from server_command import run


def compare(pairs):
    scores = [row[:2] for row in pairs]
    n = len(scores)
    usage = [(a, b) for _, _, a, b in pairs if type(a) is int and type(b) is int]
    return dict(
        paired=n,
        v8_full=sum(a == 1 for a, _ in scores),
        baseline_full=sum(b == 1 for _, b in scores),
        both_full=sum(a == b == 1 for a, b in scores),
        v8_only=sum(a == 1 and b != 1 for a, b in scores),
        baseline_only=sum(b == 1 and a != 1 for a, b in scores),
        neither_full=sum(a != 1 and b != 1 for a, b in scores),
        v8_average=sum(a for a, _ in scores) / n,
        baseline_average=sum(b for _, b in scores) / n,
        token_paired=len(usage),
        v8_episode_tokens=sum(a for a, _ in usage),
        baseline_episode_tokens=sum(b for _, b in usage),
    )


def main():
    code = Path(__file__).with_name("wz7_tail_status.py").read_text(encoding="utf-8")
    live = json.loads(run("import sys; sys.argv.append('--export')\n" + code, timeout=60))
    audit = WORK / "SAGE_v7/audit"
    baseline_data = (audit / "historical-pairing.json").read_bytes()
    originals_data = (audit / "paired-source-receipts.json").read_bytes()
    baseline = {x["task_id"]: x for x in json.loads(baseline_data)["rows"]}
    hashes = {x["task_id"]: x["v4_grade"]["task_sha256"] for x in json.loads(originals_data)}
    rows = live["rows"]
    assert len({r["task"] for r in rows}) == 66 and {r["task"] for r in rows} == hashes.keys() == baseline.keys()
    v4_pairs, vlaa_pairs = [], []
    for row in rows:
        tid = row["task"]
        assert row["task_sha256"] == hashes[tid]
        b = baseline[tid]
        v4_pairs.append((row["score"], b["v4_effective_score"], row["total_tokens"],
                         b["v4_project_tokens"] + b["v4_assistance_tokens"]))
        if b["vlaa_score"] is not None:
            vlaa_pairs.append((row["score"], b["vlaa_score"], row["total_tokens"], b["vlaa_tokens"]))
    assert len(vlaa_pairs) == 55
    report = dict(at=live["at"], campaign="WZ7 frozen 66, SAGE v8 semantic memory",
                  official=live["graded"], full=live["full"], partial=sum(0 < r["score"] < 1 for r in rows),
                  account=live["account"], tail=live["cases"], network=live["network"], rows=rows,
                  pairs={"v4": compare(v4_pairs), "vlaa_gui": compare(vlaa_pairs)},
                  source_sha256={"baseline_pairing": sha256(baseline_data).hexdigest(),
                                 "baseline_originals": sha256(originals_data).hexdigest()})
    path = WORK / "SAGE_v8/runs/wz7-frozen66-20261206/final-results.json"
    with path.open("x", encoding="utf-8") as stream:
        json.dump(report, stream, indent=2)
    print(json.dumps({k: v for k, v in report.items() if k != "rows"}, indent=2))


if __name__ == "__main__":
    main()
