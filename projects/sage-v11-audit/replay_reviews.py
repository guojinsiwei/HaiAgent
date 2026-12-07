"""Apply v11's written-evidence checks to the original, accepted terminal judgments."""
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1] / "SAGE_v11/src"))
from sage11.verification import evidence_problem


def main():
    source = HERE / "paired-traces.json"
    rows = json.loads(source.read_bytes())
    arms = {}
    for arm in ("v4", "v9", "v10"):
        summary = Counter()
        flagged = []
        for row in rows:
            record = row["arms"][arm]
            if record["status"] != "verified":
                continue
            review = record["accepted_review"]
            summary["verified"] += 1
            score = record["score"]
            group = "full" if score == 1 else "zero" if score == 0 else "partial"
            summary["verified_" + group] += 1
            # Only language evidence is under replay. Do not fabricate any blank-frame detection.
            issue = evidence_problem(review["criteria"], review["verdict"], lambda _: False,
                                     original_task=row["task"])
            if issue:
                summary["flagged_" + group] += 1
                flagged.append(dict(task=row["id"], score=score, reason=issue))
        arms[arm] = dict(counts=summary, flagged=flagged)
    report = dict(source_sha256=sha256(source.read_bytes()).hexdigest(), arms=arms,
                  scope="Written evidence only, all accepted terminal reviews from all 30 tasks per arm.")
    (HERE / "review-replay.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(report))


if __name__ == "__main__":
    main()
