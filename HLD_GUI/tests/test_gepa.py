"""Real GEPA engine tests with deterministic callbacks, no model or GUI calls."""
from dataclasses import asdict
from importlib.util import find_spec
import io
import json
from contextlib import redirect_stdout
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock, patch

from hld_gui.contracts import Usage
from hld_gui.gepa import GEPAProposer, SearchError, _decode
from hld_gui.learning import Evaluation, Feedback, Proposal
from hld_gui.schema import Bundle, Paradigm, Step, canonical


def child():
    return Bundle((Paradigm("recover", "step", (Step("monitor"),
        Step("planner", inputs=("assessment",), fresh=("assessment",)),
        Step("solver", inputs=("plan",), fresh=("plan",))), when={"route_blocked": True}),))


class AdapterContractTests(unittest.TestCase):
    def test_candidate_rejects_duplicate_keys_unknown_schema_and_extra_components(self):
        for candidate in ({"bundle": '{"schema_version":1,"schema_version":1,"paradigms":[]}'},
                          {"bundle": '{"schema_version":NaN,"paradigms":[]}'},
                          {"bundle": canonical(Bundle().to_dict()), "code": "run()"}):
            with self.assertRaises(ValueError):
                _decode(candidate)

    def test_constructor_rejects_overlap_duplicates_and_inadequate_allowance(self):
        for kwargs in (dict(training_ids=["t"], selection_ids=["t"]),
                       dict(training_ids=["t", "t"], selection_ids=["s"]),
                       dict(training_ids=["t"], selection_ids=["s"], max_evaluations=3)):
            with self.assertRaises(ValueError):
                GEPAProposer(Mock(), Mock(), minibatch_size=1, **kwargs)


@unittest.skipUnless(find_spec("gepa"), "Install the optional training extra for real GEPA tests")
class RealEngineTests(unittest.TestCase):
    def setUp(self):
        self.parent, self.child = Bundle(), child()
        self.model = Mock(return_value=Proposal(self.child.to_dict(), "Refresh evidence", Usage(7, 3)))
        self.evaluator = Mock(side_effect=lambda task, bundle, split:
            (Evaluation(task, bundle.identity, float(bundle.identity == self.child.identity), Usage(50, 10)),
             {"observed": "blocked", "bundle": bundle.identity}))
        self.state = dict(parent=self.parent.to_dict(), training=[
            asdict(Feedback("t", {"reason": "stale evidence"}, "coordination")),
            asdict(Feedback("s", {"selection_secret": "must not reach reflection"}))])

    def adapter(self, **kwargs):
        return GEPAProposer(self.model, self.evaluator, training_ids=["t"], selection_ids=["s"],
                            minibatch_size=1, max_evaluations=4, **kwargs)

    def run_search(self, adapter):
        with redirect_stdout(io.StringIO()):
            return adapter(self.state)

    def test_real_engine_selects_child_and_separates_all_usage(self):
        adapter = self.adapter()
        result = self.run_search(adapter)
        self.assertEqual(Bundle.from_dict(result.candidate).identity, self.child.identity)
        self.assertEqual(result.usage, Usage(7, 3))
        self.assertEqual(len(result.search.trials), 4)
        self.assertEqual(sum(t.usage.tokens for t in result.search.trials), 240)
        self.assertEqual(result.search.selected_id, self.child.identity)
        self.assertEqual([c.args[2] for c in self.evaluator.call_args_list],
                         ["search_selection", "search_train", "search_train", "search_selection"])
        self.assertEqual(self.model.call_count, 1)
        payload = self.model.call_args.args[0]
        self.assertNotIn("selection_secret", json.dumps(payload))
        self.assertEqual(payload["training"][0]["attribution"], "coordination")
        self.assertIn("current", payload["training"][0]["trace"])
        with self.assertRaises(ValueError):
            adapter(self.state)

    def test_disallowed_task_is_rejected_before_any_effect(self):
        self.state["training"] = self.state["training"][:1]
        with self.assertRaises(ValueError):
            self.run_search(self.adapter())
        self.model.assert_not_called()
        self.evaluator.assert_not_called()

    def test_model_transport_exception_is_not_retried_by_gepa(self):
        self.model.side_effect = RuntimeError("transport")
        with self.assertRaises(SearchError) as caught:
            self.run_search(self.adapter())
        self.assertEqual(self.model.call_count, 1)
        self.assertEqual(caught.exception.usage, Usage(None, None))
        self.assertEqual(len(caught.exception.search.trials), 2)

    def test_unknown_model_usage_stops_without_candidate_execution(self):
        self.model.return_value = Proposal(self.child.to_dict(), "change", Usage(7, None))
        with self.assertRaises(SearchError) as caught:
            self.run_search(self.adapter())
        self.assertEqual(caught.exception.usage, Usage(7, None))
        self.assertEqual(self.evaluator.call_count, 2)
        self.assertEqual(self.model.call_count, 1)

    def test_unknown_gui_usage_is_not_zero_and_is_not_retried(self):
        self.evaluator.side_effect = lambda task, bundle, split: (
            Evaluation(task, bundle.identity, None, Usage(11, None), "error", "timeout"), {})
        with self.assertRaises(SearchError) as caught:
            self.run_search(self.adapter())
        self.assertEqual(self.evaluator.call_count, 1)
        self.assertEqual(caught.exception.search.trials[0].usage, Usage(11, None))
        self.model.assert_not_called()

    def test_invalid_schema_never_reaches_gui_and_cost_is_retained(self):
        self.model.return_value = Proposal({"schema_version": 1, "paradigms": [], "code": "run()"},
                                          "invalid", Usage(7, 3))
        result = self.run_search(self.adapter())
        self.assertEqual(result.usage.tokens, 10)
        self.assertEqual(Bundle.from_dict(result.candidate).identity, self.parent.identity)
        self.assertEqual(self.evaluator.call_count, 2)

    def test_trace_failure_retains_evaluation_usage_and_stops(self):
        self.evaluator.side_effect = lambda task, bundle, split: (
            Evaluation(task, bundle.identity, 0, Usage(50, 10)), {"bad": object()})
        with self.assertRaises(SearchError) as caught:
            self.run_search(self.adapter())
        self.assertEqual(caught.exception.search.trials[0].usage.tokens, 60)
        self.assertEqual(self.evaluator.call_count, 1)

    def test_existing_output_directory_prevents_accidental_resume(self):
        with TemporaryDirectory() as directory:
            with self.assertRaises(FileExistsError):
                self.run_search(self.adapter(out=directory))
        self.evaluator.assert_not_called()

    def test_proposal_log_failure_cannot_trigger_upstream_model_retry(self):
        adapter = self.adapter()
        def record(kind, **kwargs):
            if kind == "proposal":
                raise OSError("disk unavailable")
        with patch.object(adapter, "_record", side_effect=record):
            with self.assertRaises(SearchError):
                self.run_search(adapter)
        self.assertEqual(self.model.call_count, 1)

    def test_persisted_records_keep_model_and_search_evidence(self):
        with TemporaryDirectory() as directory:
            out = Path(directory) / "search"
            result = self.run_search(self.adapter(out=out))
            records = [json.loads(line) for line in (out / "events.jsonl").read_text(encoding="utf-8").splitlines()]
            self.assertEqual(sum(r["kind"] == "evaluation" for r in records), 4)
            self.assertEqual(sum(r["kind"] == "trace" for r in records), 4)
            self.assertEqual(records[-1]["kind"], "complete")
            self.assertEqual(records[-1]["search"]["selected_id"], result.search.selected_id)

    def test_final_record_failure_preserves_all_known_costs(self):
        adapter = self.adapter()
        def record(kind, **kwargs):
            if kind in {"complete", "failed"}:
                raise OSError("disk unavailable")
        with patch.object(adapter, "_record", side_effect=record):
            with self.assertRaises(SearchError) as caught:
                self.run_search(adapter)
        self.assertEqual(caught.exception.usage.tokens, 10)
        self.assertEqual(len(caught.exception.search.trials), 4)
        self.assertEqual(self.model.call_count, 1)

    def test_invalid_candidates_have_independent_proposal_bound(self):
        self.model.return_value = Proposal({"bad": "schema"}, "invalid", Usage(7, 3))
        adapter = GEPAProposer(self.model, self.evaluator, training_ids=["t"], selection_ids=["s"],
                              minibatch_size=1, max_evaluations=100, max_proposals=2)
        result = self.run_search(adapter)
        self.assertEqual(self.model.call_count, 2)
        self.assertEqual(result.usage.tokens, 20)
        self.assertEqual(self.evaluator.call_count, 3)


if __name__ == "__main__":
    unittest.main()
