"""Real GEPA search with a deterministic editor and a simulated five-role host.

This verifies interfaces and publication. It makes no model/GUI calls and its
scores are fixture outcomes, not benchmark measurements.
"""
import argparse
from dataclasses import asdict
from importlib.metadata import version
import json
from pathlib import Path
from tempfile import TemporaryDirectory

from hld_gui import Bundle, Episode, Evaluation, Feedback, Gate, Registry, learn
from hld_gui.gepa import GEPAProposer
from offline_cycle import SimulatedHost, fixture_proposer


def evaluate(task_id, bundle, split):
    host = SimulatedHost(task_id)
    episode = Episode(host, bundle)
    for phase in ("start", "step", "review"):
        episode.dispatch(phase)
    return (Evaluation(task_id, bundle.identity, float(host.resolved), episode.usage),
            {"events": episode.events, "attribution": "coordination"})


def main(root, *, validation_evaluator=None):
    root = Path(root)
    root.mkdir(parents=True, exist_ok=True)
    baseline = Registry(root / "baseline")
    parent = baseline.initialize(Bundle())
    registry = Registry(root / "learned")
    registry.initialize(parent)
    in_flight = Episode(SimulatedHost("in-flight"), registry.pin())
    in_flight.dispatch("start")
    train_ids, select_ids = ["train-1", "train-2"], ["select-1", "select-2"]
    training = [Feedback(task, evaluate(task, parent, "train")[1], "coordination")
                for task in train_ids + select_ids]
    reflected_ids, searched = set(), []

    def editor(state):
        reflected_ids.update(item["task_id"] for item in state["training"])
        # Fixed edit verifies GEPA's real search and feedback plumbing only.
        return fixture_proposer(state)

    def search_evaluator(task, bundle, split):
        trial, trace = evaluate(task, bundle, split)
        searched.append(dict(task_id=task, bundle_id=bundle.identity, split=split,
                             score=trial.score, usage=asdict(trial.usage)))
        return trial, trace

    proposer = GEPAProposer(editor, search_evaluator,
                            training_ids=train_ids, selection_ids=select_ids,
                            max_evaluations=12, minibatch_size=2, seed=0,
                            out=root / "search")
    validator = validation_evaluator or (lambda task, bundle, split: evaluate(task, bundle, split)[0])
    result = learn(parent, training, ["dev-1", "dev-2"], ["confirm-1", "confirm-2"],
                   proposer, validator, gate=Gate(min_cases=2), heldout_ids=["test-1"],
                   out=root / "learning")
    before = registry.pin().identity
    if result.approved:
        registry.publish(result, expected_parent=parent.identity)
    in_flight.dispatch("step")
    old_review = in_flight.dispatch("review")
    control, _ = evaluate("test-1", baseline.pin(), "test")
    learned, trace = evaluate("test-1", registry.pin(), "test")
    report = dict(mode="real_gepa_engine_simulated_contract_check",
                  real_gui=False, paid_model=False, gepa_version=version("gepa"),
                  approved=result.approved, reason=result.reason,
                  parent_id=parent.identity, before_publication=before,
                  published_id=registry.pin().identity,
                  baseline_id=baseline.pin().identity,
                  old_episode_pinned=in_flight.bundle.identity == parent.identity,
                  old_episode_accepted=old_review.accepted,
                  control_fixture_score=control.score, learned_fixture_score=learned.score,
                  search_evaluations=searched, reflected_task_ids=sorted(reflected_ids),
                  learning_accounting=result.to_dict()["accounting"],
                  selected_paradigms=[event["paradigm"] for event in trace["events"]
                                      if event["event"] == "selection"])
    (root / "report.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    if args.output:
        print(json.dumps(main(args.output), indent=2))
    else:
        with TemporaryDirectory(prefix="hld-gepa-cycle-") as directory:
            print(json.dumps(main(directory), indent=2))
