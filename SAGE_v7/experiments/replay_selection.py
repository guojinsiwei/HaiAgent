"""Re-evaluate the archived v4 edge-rewrite diagnostic with the v7 selection rule."""
import argparse
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from sage7.core import Graph
from sage7.evolution import Trial, assess


def replay(archive):
    evidence = json.loads(Path(archive).read_text(encoding="utf-8-sig"))
    proposal_dir = "v4/search/v4/round-00/"
    inputs = evidence[proposal_dir + "proposal-input.json"]
    parent = Graph.from_dict(inputs["graph"])
    child = Graph.from_dict(evidence[proposal_dir + "proposal.json"]["graph"])
    training_ids = [row["task_id"] for row in inputs["training"]]

    def rows(arm):
        prefix = f"v4/validation/{arm}/"
        trials = []
        for key, result in evidence.items():
            if key.startswith(prefix) and key.endswith("/result.json"):
                grade = evidence[key.removesuffix("result.json") + "grade.json"]
                if grade["status"] != "graded" or grade["cleaned"] is not True:
                    raise ValueError(f"Unfinished validation grade: {key}")
                trials.append(Trial.from_records(result, grade))
        return trials

    old, new = rows("parent"), rows("candidate")
    review = assess(parent, child, training_ids, old, new)
    original = evidence["v4/review.json"]
    if original["scores"] != review["scores"] or original["tokens"] != review["tokens"]:
        raise ValueError("Per-trial scores or usage disagree with archived review")
    return {"historical_approved": original["approved"], "replayed_review": review,
            "episode_status": {label: {r.task_id: r.episode_status for r in group}
                               for label, group in (("parent", old), ("candidate", new))}}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path)
    print(json.dumps(replay(parser.parse_args().archive), ensure_ascii=False, indent=2))
