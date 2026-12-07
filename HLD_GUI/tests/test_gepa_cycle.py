"""Optional integration checks exercise the installed GEPA engine, without APIs."""
from dataclasses import replace
import importlib.util
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest

from hld_gui import Bundle, Feedback, Gate, Registry, Usage, learn


@unittest.skipUnless(importlib.util.find_spec("gepa"), "Install the optional GEPA extra for engine checks")
class GEPACycleTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        examples = Path(__file__).resolve().parents[1] / "examples"
        # The executable example reuses the existing simulated host fixture.
        sys.path.insert(0, str(examples))
        try:
            spec = importlib.util.spec_from_file_location("gepa_cycle", examples / "gepa_cycle.py")
            cls.example = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(cls.example)
        finally:
            sys.path.remove(str(examples))

    def test_actual_engine_search_validation_publication_and_fixed_control(self):
        with TemporaryDirectory() as directory:
            report = self.example.main(directory)
            parent = Bundle().identity
            self.assertTrue(report["approved"], report)
            self.assertEqual(report["baseline_id"], parent)
            self.assertEqual(report["before_publication"], parent)
            self.assertNotEqual(report["published_id"], parent)
            self.assertTrue(report["old_episode_pinned"])
            self.assertFalse(report["old_episode_accepted"])
            self.assertEqual(report["control_fixture_score"], 0)
            self.assertEqual(report["learned_fixture_score"], 1)
            self.assertIn("resolve_evidence_conflict", report["selected_paradigms"])
            evaluations = report["search_evaluations"]
            self.assertEqual({row["bundle_id"] for row in evaluations}, {parent, report["published_id"]})
            self.assertTrue(report["reflected_task_ids"])
            allowed = {"train-1", "train-2", "select-1", "select-2"}
            self.assertLessEqual(set(report["reflected_task_ids"]), allowed)
            self.assertLessEqual({row["task_id"] for row in evaluations}, allowed)
            self.assertFalse(report["real_gui"])
            self.assertFalse(report["paid_model"])
            receipts = list((Path(directory) / "learned" / "receipts").glob("*.json"))
            self.assertEqual(len(receipts), 1)
            receipt = json.loads(receipts[0].read_text(encoding="utf-8"))
            self.assertEqual(receipt["plan"]["heldout"], ["test-1"])
            self.assertEqual(receipt["accounting"], report["learning_accounting"])
            search_tokens = sum(row["usage"]["input_tokens"] + row["usage"]["output_tokens"]
                                for row in evaluations)
            self.assertEqual(receipt["accounting"]["search_known_tokens"], search_tokens)
            self.assertEqual(receipt["accounting"]["search_evaluations"], len(evaluations))
            self.assertEqual(receipt["accounting"]["proposal_tokens"], 0)
            self.assertEqual(receipt["accounting"]["search_unknown_runs"], 0)
            self.assertEqual(len(list((Path(directory) / "baseline" / "versions").glob("*.json"))), 1)

    def test_search_winner_with_confirmation_regression_is_not_published(self):
        parent = Bundle().identity

        def validation(task, bundle, split):
            evaluation, _ = self.example.evaluate(task, bundle, split)
            if split == "confirmation":
                evaluation = replace(evaluation, score=1 if bundle.identity == parent else 0)
            return evaluation

        with TemporaryDirectory() as directory:
            report = self.example.main(directory, validation_evaluator=validation)
            self.assertFalse(report["approved"])
            self.assertEqual(report["reason"], "confirmation:quality_regression")
            self.assertEqual(report["published_id"], parent)
            self.assertEqual(report["baseline_id"], parent)
            self.assertEqual(report["learned_fixture_score"], 0)
            self.assertFalse((Path(directory) / "learned" / "receipts").exists())

    def test_upstream_reflection_retry_cannot_repeat_an_unknown_paid_request(self):
        from hld_gui.gepa import GEPAProposer
        requests, validation = [], []

        def unavailable(state):
            requests.append(state)
            error = TimeoutError("provider response uncertain")
            error.usage = Usage(None, None)
            raise error

        def forbidden_validation(*args):
            validation.append(args)
            raise AssertionError("Failed search cannot enter publication validation")

        with TemporaryDirectory() as directory:
            parent = Bundle()
            registry = Registry(Path(directory) / "registry")
            registry.initialize(parent)
            proposer = GEPAProposer(unavailable, self.example.evaluate,
                training_ids=["train-1"], selection_ids=["select-1"],
                max_evaluations=6, minibatch_size=1, out=Path(directory) / "search")
            result = learn(parent, [Feedback("train-1", {}), Feedback("select-1", {})],
                ["dev-1"], ["confirm-1"], proposer, forbidden_validation,
                gate=Gate(min_cases=1), heldout_ids=["test-1"])
            self.assertEqual(len(requests), 1)
            self.assertFalse(validation)
            self.assertFalse(result.approved)
            with self.assertRaises(ValueError):
                registry.publish(result, expected_parent=parent.identity)
            self.assertEqual(registry.pin().identity, parent.identity)

    def test_trace_write_failure_after_reflection_cannot_repeat_model_request(self):
        from hld_gui.gepa import GEPAProposer
        requests = []

        def editor(state):
            requests.append(state)
            return self.example.fixture_proposer(state)

        with TemporaryDirectory() as directory:
            proposer = GEPAProposer(editor, self.example.evaluate,
                training_ids=["train-1"], selection_ids=["select-1"],
                max_evaluations=6, minibatch_size=1, out=Path(directory) / "search")
            record = proposer._record

            def full_disk(kind, **data):
                if kind == "proposal":
                    raise OSError("fixture disk full after a successful model response")
                return record(kind, **data)

            proposer._record = full_disk
            result = learn(Bundle(), [Feedback("train-1", {}), Feedback("select-1", {})],
                ["dev-1"], ["confirm-1"], proposer,
                lambda *args: self.fail("Failed trace persistence cannot enter validation"),
                gate=Gate(min_cases=1))
            self.assertEqual(len(requests), 1)
            self.assertFalse(result.approved)


if __name__ == "__main__":
    unittest.main()
