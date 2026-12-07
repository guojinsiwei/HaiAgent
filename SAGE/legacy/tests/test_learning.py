import json
import tempfile
import unittest
from pathlib import Path

from sage.learning import Decision, Policy, Trial, propose, register, review


def run(task, split, policy, score, tokens, counts, comparison_key="frozen-setup", feedback="none"):
    return Trial(task, split, policy, score, tokens, tuple(
        Decision(n, "plan" if policy.should_plan(n, feedback) else "continue", feedback)
        for n in counts), comparison_key)


class LearningTest(unittest.TestCase):
    def setUp(self):
        self.parent = Policy(2)
        self.training = run("train-a", "train", self.parent, 0, 100, [0, 1])
        self.proposal = propose(self.parent, [self.training])
        self.child = self.proposal.candidate
        self.old = run("dev-a", "validation", self.parent, 0.5, 100, [1])
        self.new = run("dev-a", "validation", self.child, 1, 90, [1])

    def test_only_train_evidence_can_propose(self):
        self.assertEqual(self.child, Policy(1))
        self.assertEqual(self.proposal.supporting_ids, ("train-a",))
        complete = run("train-b", "train", self.parent, 1, 100, [2])
        self.assertEqual(propose(self.parent, [complete]).candidate, Policy(3))
        self.assertIsNone(propose(self.parent, [run("train-c", "train", self.parent, None, None, [1])]))
        with self.assertRaises(ValueError):
            propose(self.parent, [self.old])

    def test_pair_requires_changed_decisions_on_the_same_task(self):
        different_key = run("dev-b", "validation", self.child, 1, 90, [1])
        self.assertFalse(review(self.proposal, [self.old], [different_key]).approved)
        uncovered = run("dev-a", "validation", self.child, 1, 90, [0])
        self.assertFalse(review(self.proposal, [self.old], [uncovered]).approved)
        with self.assertRaises(ValueError):
            Trial("dev-a", "validation", self.child, 1, 90, (Decision(1, "continue"),), "frozen-setup")
        with self.assertRaises(ValueError):
            review(self.proposal, [self.old, self.old], [self.new])

    def test_revisit_adds_a_planner_edge_only_for_observed_revisits(self):
        trace = run("train-r", "train", self.parent, 0, 80, [1], feedback="revisit")
        proposal = propose(self.parent, [trace, self.training])
        self.assertEqual(proposal.candidate, Policy(2, True))
        self.assertEqual(proposal.supporting_ids, ("train-r",))
        self.assertFalse(proposal.candidate.should_plan(1, "changed"))
        parent = run("dev-r", "validation", self.parent, 0, 50, [1], feedback="revisit")
        child = run("dev-r", "validation", proposal.candidate, 1, 50, [1], feedback="revisit")
        self.assertTrue(review(proposal, [parent], [child]).approved)
        other_state = run("dev-r", "validation", self.parent, 0, 50, [1], feedback="unchanged")
        self.assertFalse(review(proposal, [other_state], [child]).approved)
        no_change = run("train-r", "train", self.parent, 0, 80, [2], feedback="revisit")
        self.assertIsNone(propose(self.parent, [no_change]))

    def test_threshold_updates_preserve_existing_revisit_edge(self):
        policy = Policy(3, True)
        trace = run("train", "train", policy, 0, 80, [2], feedback="unchanged")
        self.assertEqual(propose(policy, [trace]).candidate, Policy(2, True))

    def test_legacy_policy_and_decisions_are_readable(self):
        record = {
            "task_id": "legacy", "split": "train", "policy": {"stall_limit": 2},
            "score": 1, "tokens": 10, "comparison_key": "old",
            "decisions": [{"stalled_steps": 1, "action": "continue"}],
        }
        trial = Trial.from_dict(record)
        self.assertEqual(trial.policy, Policy(2, False))
        self.assertEqual(trial.decisions[0].feedback, "none")
        with self.assertRaises(ValueError):
            Policy(2, 1)
        with self.assertRaises(ValueError):
            Policy().should_plan(0, "invented")

    def test_pair_requires_the_same_execution_configuration(self):
        different_budget = run("dev-a", "validation", self.child, 1, 80, [1], "smaller-budget")
        self.assertFalse(review(self.proposal, [self.old], [different_budget]).approved)
        for missing_key in (None, "", " "):
            with self.assertRaises(ValueError):
                run("dev-a", "validation", self.child, 1, 80, [1], missing_key)

    def test_disjoint_training_and_validation_with_no_test_leakage(self):
        rows = [run("train-a", "validation", policy, 1, 90, [1]) for policy in (self.parent, self.child)]
        self.assertFalse(review(self.proposal, [rows[0]], [rows[1]]).approved)
        with self.assertRaises(ValueError):
            review(self.proposal, [self.old], [run("dev-a", "test", self.child, 1, 90, [1])])

    def test_token_and_score_boundaries(self):
        for score, tokens in [(None, 50), (1, None), (1, 101), (0, 20), (0.5, 100)]:
            with self.subTest(score=score, tokens=tokens):
                row = run("dev-a", "validation", self.child, score, tokens, [1])
                self.assertFalse(review(self.proposal, [self.old], [row]).approved)
        row = run("dev-a", "validation", self.child, 0.5, 99, [1])
        self.assertTrue(review(self.proposal, [self.old], [row]).approved)

    def test_atomic_receipts_roundtrip_and_rejection(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "version.json"
            self.assertFalse(register(self.proposal, [self.old], [], path).approved)
            self.assertFalse(path.exists())
            for _ in range(2):
                self.assertTrue(register(self.proposal, [self.old], [self.new], path).approved)
            self.assertEqual(Policy.load(path), self.child)
            saved = json.loads(path.read_text(encoding="utf-8"))
            self.assertEqual(Trial.from_dict(saved["candidate_trials"][0]), self.new)
            self.assertEqual(saved["review"]["covered_tasks"], ["dev-a"])
            changed = run("dev-a", "validation", self.child, 1, 91, [1])
            with self.assertRaises(FileExistsError):
                register(self.proposal, [self.old], [changed], path)

    def test_malformed_policies_and_incomplete_usage(self):
        for invalid in [True, 1.5, 0, 6]:
            with self.assertRaises(ValueError):
                Policy(invalid)
        for invalid in [float("nan"), True, -1]:
            with self.assertRaises(ValueError):
                run("bad", "train", self.parent, invalid, 10, [])
