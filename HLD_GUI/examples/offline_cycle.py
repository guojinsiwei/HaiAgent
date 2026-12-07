"""Executable contract demonstration, using a simulated host and fixture proposer.

This is an offline integration check, not GUI/model performance evidence.
"""
import json
from pathlib import Path
from tempfile import TemporaryDirectory

from hld_gui import Bundle, Episode, Observation, Paradigm, RoleReply, Step, Usage
from hld_gui.learning import Evaluation, Feedback, Gate, Proposal, learn
from hld_gui.registry import Registry


class SimulatedHost:
    """An existing five-role agent represented by two public callbacks."""
    def __init__(self, task_id):
        self.task_id = task_id
        self.revision = 0
        self.conflict = False
        self.resolved = False
        self.prepared_revision = None

    def observe(self):
        return Observation(self.task_id, "Resolve the newly observed evidence conflict", self.revision,
            {"evidence_conflict": self.conflict, "completion_claimed": self.resolved},
            {"observed_conflict": self.conflict, "resolved": self.resolved})

    def invoke(self, request):
        # Exploration logic is unchanged between bundles. Planner can consume
        # fresh assessment only when the harness actually hands it over.
        role = request.role
        value = {"observed_revision": request.observation.revision}
        signals = {}
        accepted = None
        if role == "monitor":
            value["evidence_conflict"] = self.conflict
            signals = {"evidence_conflict": self.conflict, "replan_requested": False}
        if role == "planner":
            assessment = request.artifacts.get("assessment")
            self.prepared_revision = (assessment.revision if assessment and assessment.value.get("evidence_conflict") else None)
        if role == "solver":
            self.resolved = self.conflict and self.prepared_revision == self.revision
            self.conflict = not self.resolved
            self.revision += 1
            value["acknowledged"] = True
        if role == "critic":
            accepted = self.resolved
        return RoleReply(value, request.observation.revision, Usage(20, 5), signals, accepted)


def evaluate(task_id, bundle, split):
    host = SimulatedHost(task_id)
    episode = Episode(host, bundle)
    episode.dispatch("start")
    episode.dispatch("step")
    episode.dispatch("review")
    # This simulated environment's independent scoring; never fed to host roles.
    return Evaluation(task_id, bundle.identity, float(host.resolved), episode.usage)


def fixture_proposer(state):
    """A deterministic test fixture, explicitly not an LLM learner."""
    candidate = Bundle((Paradigm("resolve_evidence_conflict", "step", (
        Step("monitor", inputs=("plan", "action")),
        Step("planner", inputs=("plan", "assessment"), fresh=("assessment",)),
        Step("solver", inputs=("plan", "assessment"), fresh=("plan", "assessment")),
    ), when={"evidence_conflict": True}, priority=10),))
    return Proposal(candidate.to_dict(), "Pass fresh conflict assessment to Planner before Solver", Usage(0, 0))


def main(root):
    root = Path(root)
    registry = Registry(root/'registry')
    parent = registry.initialize(Bundle())
    training_host = SimulatedHost("train-1")
    old_episode = Episode(training_host, parent)
    old_episode.dispatch("start")
    old_episode.dispatch("step")
    feedback = Feedback("train-1", {"events": old_episode.events}, attribution="coordination")
    result = learn(parent, [feedback], ["dev-1", "dev-2"], ["confirm-1", "confirm-2"],
                   fixture_proposer, evaluate, gate=Gate(min_cases=2), out=root/'learning')
    if not result.approved:
        raise AssertionError(result.to_dict())
    published = registry.publish(result, expected_parent=parent.identity)
    assert old_episode.bundle.identity == parent.identity
    new_episode = Episode(SimulatedHost("test-1"), registry.pin())
    first = new_episode.dispatch("start")
    second = new_episode.dispatch("step")
    review = new_episode.dispatch("review")
    assert second.paradigm == "resolve_evidence_conflict" and review.accepted
    # A normal state still uses the fallback; the learned selector is conditional.
    report = dict(mode="offline_simulated_contract_check", approved=result.approved,
        parent_id=parent.identity, published_id=published.identity,
        phases=[first.paradigm, second.paradigm, review.paradigm],
        selected_roles=list(second.roles), accepted=review.accepted,
        old_episode_pinned=old_episode.bundle.identity==parent.identity,
        learning_accounting=result.to_dict()["accounting"])
    return report


if __name__ == "__main__":
    with TemporaryDirectory(prefix="hld-gui-") as root:
        print(json.dumps(main(root), indent=2))
