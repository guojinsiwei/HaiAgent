"""Test inference and accounting boundaries with fixed synthetic receipts."""
from copy import deepcopy
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "experiments"))
try:
    from evaluation_report import paired_report
finally:
    sys.path.pop(0)


def receipt(task, arm, score, *, input_tokens=90, output_tokens=10, error=None):
    return dict(split=arm + "_test", evaluation=dict(task_id=task, bundle_id=arm,
        score=score, usage=dict(input_tokens=input_tokens, output_tokens=output_tokens),
        status="complete" if error is None else "error", error=error),
        api_calls=2, cached_input_tokens=30)


class PairedReportTests(unittest.TestCase):
    def setUp(self):
        self.ids = ["a", "b", "c", "d"]
        self.groups = dict(a="family1", b="family1", c="family2", d="family3")
        self.records = [receipt(task, arm, score) for task, old, new in
            [("a", 0, 1), ("b", 1, 1), ("c", 1, 0), ("d", .5, 1)]
            for arm, score in (("baseline", old), ("learned", new))]

    def report(self, records=None, **kwargs):
        return paired_report(self.records if records is None else records, self.ids,
            self.groups, baseline_id="baseline", candidate_id="learned", samples=200, **kwargs)

    def test_complete_paired_scores_preserve_improvements_and_regressions(self):
        result = self.report()
        self.assertEqual((result["planned"], result["complete_pairs"], result["unresolved"]), (4, 4, 0))
        self.assertEqual(result["paired"]["success_rate_delta"], .25)
        self.assertEqual(result["paired"]["mean_score_delta"], .125)
        self.assertEqual([result["paired"][key] for key in ("wins", "losses", "ties")], [2, 1, 1])
        self.assertEqual(result["arms"]["baseline_test"]["planned_success_rate_bounds"], [.5, .5])
        self.assertEqual(result["paired"]["costs"]["learned_test"]["total_tokens"], 400)
        self.assertIsNotNone(result["inference"])

    def test_unknown_usage_does_not_become_zero_cost_or_quality_failure(self):
        records = deepcopy(self.records)
        records[0]["evaluation"]["usage"]["input_tokens"] = None
        result = self.report(records)
        arm = result["arms"]["baseline_test"]
        self.assertEqual((arm["valid"], arm["invalid"], arm["missing"]), (3, 1, 0))
        self.assertEqual(arm["all_observed_costs"]["known_tokens"], 310)
        self.assertEqual(arm["all_observed_costs"]["unknown_token_runs"], 1)
        self.assertIsNone(arm["all_observed_costs"]["total_tokens"])
        self.assertEqual(arm["planned_success_rate_bounds"], [.5, .75])
        self.assertIsNone(result["inference"])

    def test_missing_and_engineering_invalid_pairs_remain_unresolved(self):
        records = deepcopy(self.records[:-1])
        records[0]["evaluation"].update(status="error", error="provider", score=None)
        result = self.report(records)
        self.assertEqual(result["unresolved"], 2)
        self.assertEqual(result["complete_pairs"], 2)
        self.assertEqual(result["arms"]["baseline_test"]["invalid"], 1)
        self.assertEqual(result["arms"]["learned_test"]["missing"], 1)
        self.assertIsNone(result["inference"])
        self.assertEqual(result["inference_unavailable_reason"], "incomplete_pairs")
        self.assertEqual(result["arms"]["baseline_test"]["all_observed_costs"]["total_tokens"], 400)
        self.assertEqual(result["paired"]["costs"]["baseline_test"]["total_tokens"], 200)

    def test_duplicate_attempts_and_identity_mismatches_are_rejected(self):
        with self.assertRaisesRegex(ValueError, "Duplicate"):
            self.report(self.records + [self.records[0]])
        for field, value in (("task_id", "not-planned"), ("bundle_id", "another-candidate")):
            records = deepcopy(self.records)
            records[0]["evaluation"][field] = value
            with self.subTest(field=field), self.assertRaises(ValueError):
                self.report(records)
        records = deepcopy(self.records)
        records[0]["split"] = "development"
        with self.assertRaises(ValueError):
            self.report(records)

    def test_bootstrap_is_reproducible_and_keeps_family_clusters(self):
        first, second = self.report(seed=42), self.report(seed=42)
        self.assertEqual(first, second)
        self.assertEqual(first["inference"]["families"], 3)
        self.groups = {task: "same_family" for task in self.ids}
        result = self.report()
        self.assertIsNone(result["inference"])
        self.assertEqual(result["inference_unavailable_reason"], "fewer_than_two_task_families")

    def test_unknown_calls_are_separate_from_unknown_tokens(self):
        records = deepcopy(self.records)
        records[0].pop("api_calls")
        records[0]["cached_input_tokens"] = None
        result = self.report(records)
        cost = result["arms"]["baseline_test"]["all_observed_costs"]
        self.assertEqual(cost["unknown_api_runs"], 1)
        self.assertEqual(cost["known_api_calls"], 6)
        self.assertIsNone(cost["total_api_calls"])
        self.assertEqual(cost["unknown_cache_runs"], 1)
        self.assertEqual(cost["total_tokens"], 400)
        self.assertIsNotNone(result["inference"])

    def test_empty_evidence_preserves_plan_without_fabricating_scores(self):
        result = self.report([])
        self.assertEqual(result["unresolved"], 4)
        self.assertIsNone(result["paired"]["success_rate_delta"])
        self.assertEqual(result["arms"]["baseline_test"]["planned_success_rate_bounds"], [0, 1])

    def test_invalid_plan_and_negative_accounting_fail_closed(self):
        self.groups.pop("d")
        with self.assertRaises(ValueError):
            self.report()
        self.groups["d"] = "family3"
        self.records[0]["api_calls"] = -1
        with self.assertRaises(ValueError):
            self.report()


if __name__ == "__main__":
    unittest.main()
