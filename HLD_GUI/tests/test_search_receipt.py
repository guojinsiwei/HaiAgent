from dataclasses import replace
import unittest
from unittest.mock import Mock

from hld_gui.contracts import Usage
from hld_gui.gepa import SearchError
from hld_gui.learning import Evaluation, Feedback, Gate, Proposal, SearchReceipt, learn
from hld_gui.schema import Bundle, Paradigm, Step


class SearchReceiptTests(unittest.TestCase):
    def setUp(self):
        self.parent = Bundle()
        self.child = Bundle((Paradigm("direct", "step", (Step("solver"),),
                                     when={"no_progress": False}),))
        self.search = SearchReceipt("test_optimizer", ("train",), ("select",), (
            Evaluation("train", self.child.identity, 1, Usage(10, 2)),
            Evaluation("select", self.child.identity, 1, Usage(10, 2))), self.child.identity)
        self.evaluator = Mock(side_effect=lambda task, bundle, split: Evaluation(
            task, bundle.identity, 1, Usage(90 if bundle == self.parent else 60, 10)))

    def run_learning(self, receipt=None, proposer=None):
        return learn(self.parent, [Feedback("train", {}), Feedback("select", {})],
                     ["dev"], ["confirm"], proposer or (lambda _: Proposal(
                         self.child.to_dict(), "Avoid unnecessary work", Usage(5, 2),
                         self.search if receipt is None else receipt)), self.evaluator,
                     heldout_ids=["test"], gate=Gate(min_cases=1))

    def test_valid_search_flows_through_gate_with_separate_accounting(self):
        result = self.run_learning()
        self.assertTrue(result.approved)
        self.assertEqual(result.to_dict()["accounting"], dict(
            proposal_tokens=7, search_known_tokens=24, search_unknown_runs=0,
            search_evaluations=2, evaluation_known_tokens=340, evaluation_unknown_runs=0))

    def test_mismatched_selected_candidate_blocks_validation(self):
        result = self.run_learning(replace(self.search, selected_id=self.parent.identity))
        self.assertEqual(result.reason, "invalid_search_receipt")
        self.evaluator.assert_not_called()

    def test_missing_selection_evidence_blocks_validation(self):
        result = self.run_learning(replace(self.search, trials=self.search.trials[:1]))
        self.assertEqual(result.reason, "invalid_search_receipt")
        self.evaluator.assert_not_called()

    def test_unknown_trial_cost_blocks_publication_and_preserves_known_component(self):
        trials = (self.search.trials[0], replace(self.search.trials[1], usage=Usage(10, None)))
        result = self.run_learning(replace(self.search, trials=trials))
        self.assertFalse(result.approved)
        self.assertEqual(result.to_dict()["accounting"]["search_known_tokens"], 22)
        self.assertEqual(result.to_dict()["accounting"]["search_unknown_runs"], 1)
        self.evaluator.assert_not_called()

    def test_search_outside_learning_pool_blocks_validation(self):
        result = self.run_learning(replace(self.search, selection_ids=("test",)))
        self.assertEqual(result.reason, "invalid_search_receipt")
        self.evaluator.assert_not_called()

    def test_engineering_failure_is_retained_and_blocks_validation(self):
        failed = replace(self.search.trials[1], score=None, status="error", error="environment_failed")
        result = self.run_learning(replace(self.search, trials=(self.search.trials[0], failed)))
        self.assertEqual(result.reason, "invalid_search_receipt")
        self.assertEqual(result.to_dict()["accounting"]["search_known_tokens"], 24)
        self.evaluator.assert_not_called()

    def test_search_exception_retains_partial_trials_and_reflection_costs(self):
        def proposer(_):
            raise SearchError("interrupted", Usage(5, None), self.search)
        result = self.run_learning(proposer=proposer)
        self.assertEqual(result.reason, "proposal_error:SearchError")
        self.assertEqual(result.proposal_usage, Usage(5, None))
        self.assertEqual(result.to_dict()["accounting"]["search_known_tokens"], 24)
        self.evaluator.assert_not_called()

    def test_approved_property_revalidates_search_instead_of_trusting_flag(self):
        result = self.run_learning()
        for receipt in (replace(self.search, selected_id=self.parent.identity),
                        replace(self.search, trials=self.search.trials[:1]),
                        replace(self.search, selection_ids=("dev",))):
            with self.subTest(receipt=receipt):
                self.assertFalse(replace(result, search=receipt).approved)


if __name__ == "__main__":
    unittest.main()
