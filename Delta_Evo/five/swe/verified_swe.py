"""Read-only admission evidence. Check six public image IDs, tasks, and prior no-op controls."""
from pathlib import Path
import sys
from adapter_swe import VERIFIED, HERE, read, sha, ensure, one


def controls(benchmark):
    stem = {"sweverified": "verified-check", "swepro": "pro-v2-check"}[benchmark]
    registry = VERIFIED if benchmark == "sweverified" else read(HERE / "pro-files.json")
    complete = []
    for task in registry:
        matches = list(HERE.glob(stem + "*/" + task + "/verified.json"))
        if not matches:
            continue
        control, = matches
        row = one(benchmark, task)
        result = read(control)
        ensure(result["row"] == row, "image or metadata changed")
        ensure(result["result"]["score"] == 0 and result["result"]["id"] == row["id"],
               "negative control disagrees")
        base = control.parent
        ensure((base / "model.patch").stat().st_size == 0, "control contains changes")
        for name, score in ([("swe-grade", 0), ("gold", 1)] if benchmark == "swepro"
                            else [("swe-grade", 0)]):
            official = read(base / name / "official.json")
            verifier = base / name / "verifier"
            report = verifier / ("output.json" if benchmark == "swepro" else "report.json")
            ensure(official["image"] == row["image_id"] and official["id"] == task
                   and official["score"] == score and official["report"] == sha(report)
                   and (verifier / "reward.txt").read_text().strip() == str(score),
                   "official result changed")
        complete.append(task)
    print(benchmark, len(complete), "of", len(registry), "verified", flush=True)
    return len(complete) == len(registry) == 6


if __name__ == "__main__":
    if len(sys.argv) != 2:
        raise SystemExit("specify sweverified or swepro")
    raise SystemExit(0 if controls(sys.argv[1]) else 2)
