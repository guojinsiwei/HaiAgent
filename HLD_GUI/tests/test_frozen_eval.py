"""Frozen regression campaigns reuse isolated workers; all effects are fixtures."""
from dataclasses import asdict
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from threading import Barrier
import unittest
from unittest.mock import patch

from hld_gui import Bundle, Evaluation, Usage

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "experiments"))
import frozen_eval as frozen


class FrozenEvaluationTests(unittest.TestCase):
    def setUp(self):
        self.temp = TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.manifest = [dict(id="task-" + str(i), group="app", task=dict(
            id="task-" + str(i), instruction="Inspect the setting", evaluator={"opaque": True})) for i in range(3)]
        self.plan = frozen.seal_plan(self.manifest, Bundle(), dict(model="fixture", max_calls=10),
            dataset_revision="fixture:369", max_workers=3, protected_ids=["heldout-17"],
            provenance=dict(workflow_source="archived-v4/workflow.json", workflow_sha256="a"*64,
                evidence={"parent_score": .5, "candidate_score": .6},
                selection_rule="Frozen task order before running", exposure="Historical development data"))
        self.plan_path, self.out = self.root / "input.json", self.root / "run"
        frozen.write(self.plan_path, self.plan)
        self.started = []

    def evaluator(self, outcomes=None, barrier=None):
        parent = self
        outcomes = outcomes or {}
        class FixtureEvaluator:
            def __init__(self, root, config, tasks, *, study_root):
                self.root, self.config, self.tasks, self.study_root = Path(root), config, tasks, study_root
            def __call__(self, task_id, bundle, split):
                parent.started.append(task_id)
                if barrier is not None and task_id in {"task-0", "task-1"}:
                    barrier.wait(timeout=5)
                outcome = outcomes.get(task_id, "success")
                if outcome == "missing":
                    raise RuntimeError("Fixture unknown worker outcome")
                attempt = self.root / "evaluations" / split / task_id / "attempt"
                attempt.mkdir(parents=True)
                frozen.write(attempt / "job.json", dict(task=self.tasks[task_id], config=self.config,
                    bundle=bundle.to_dict(), split=split, output=str(attempt)))
                trial = Evaluation(task_id, bundle.identity, 0 if outcome == "zero" else 1,
                    Usage(None, None) if outcome == "unknown" else Usage(100, 20),
                    "error" if outcome in {"error", "unknown"} else "complete",
                    "fixture" if outcome in {"error", "unknown"} else None)
                receipt = dict(evaluation=asdict(trial), split=split, cleaned=outcome != "uncleaned",
                    api_calls=2, cached_input_tokens=40,
                    maintenance=dict(usage=asdict(Usage(9, 1)), api_calls=1, cached_input_tokens=0))
                frozen.write(attempt / "result.json", receipt)
                frozen.write(attempt / "status.json", dict(phase="finished", **receipt))
                return trial, {}
        return FixtureEvaluator

    def run_with(self, outcomes=None, **kwargs):
        with patch.object(frozen, "Evaluator", self.evaluator(outcomes)):
            return frozen.run(self.plan_path, self.out, **kwargs)

    def test_one_frozen_bundle_uses_real_evaluator_interface_and_separate_accounting(self):
        summary = self.run_with({"task-1": "zero"})
        self.assertEqual(summary["planned"], 3)
        self.assertEqual(summary["valid"], 3)
        self.assertEqual(summary["successes"], 2)
        self.assertEqual(summary["success_rate_bounds"], [2/3, 2/3])
        self.assertEqual(summary["method"]["input_tokens_known_sum"], 300)
        self.assertEqual(summary["maintenance"]["input_tokens_known_sum"], 27)
        self.assertEqual(summary["controller_status"], "finished")
        self.assertEqual(len(self.started), 3)
        self.assertEqual(frozen._read(self.out / "plan.json"), self.plan)
        self.assertFalse((self.out / "study").exists())
        self.assertFalse((self.out / "learned").exists())

    def test_unknown_cost_and_cleaned_engineering_failure_do_not_stop_other_tasks(self):
        summary = self.run_with({"task-0": "unknown", "task-1": "error"})
        self.assertEqual(summary["valid"], 1)
        self.assertEqual(summary["finalized"], 3)
        self.assertEqual(summary["unresolved"], 2)
        self.assertEqual(summary["method"]["input_tokens_unknown_cases"], 1)
        self.assertEqual(summary["method"]["input_tokens_known_sum"], 200)
        self.assertEqual(summary["maintenance"]["input_tokens_known_sum"], 27)
        self.assertEqual(self.started, ["task-0", "task-1", "task-2"])

    def test_partial_unknown_attempt_uses_capacity_without_replaying_or_blocking_healthy_slot(self):
        summary = self.run_with({"task-0": "missing"}, workers=2)
        self.assertEqual(summary["quarantined"], 1)
        self.assertEqual(summary["held_slots"], 1)
        self.assertEqual(summary["valid"], 2)
        self.assertEqual(summary["unknown_attempts_without_receipt"], 1)
        before = self.started[:]
        self.run_with(workers=2, resume=True)
        self.assertEqual(self.started, before)

    def test_no_spare_capacity_holds_new_tasks_when_cleanup_unknown(self):
        summary = self.run_with({"task-0": "uncleaned"}, workers=1)
        self.assertEqual(self.started, ["task-0"])
        self.assertEqual(summary["controller_status"], "held")
        self.assertEqual(summary["pending"], 2)
        self.assertEqual(summary["valid"], 0)
        self.assertEqual(summary["held_slots"], 1)

    def test_finished_error_and_zero_score_are_not_retried_on_resume(self):
        summary = self.run_with({"task-0": "error", "task-1": "zero"})
        self.started.clear()
        second = self.run_with(resume=True)
        self.assertEqual(self.started, [])
        self.assertEqual(second["successes"], summary["successes"])
        self.assertEqual(second["method"], summary["method"])
        with self.assertRaises(FileExistsError):
            self.run_with()

    def test_changed_finished_receipt_is_quarantined_without_replay(self):
        self.run_with()
        attempt = next((self.out / "cases" / "task-0").glob("evaluations/*/*/*"))
        receipt = frozen._read(attempt / "result.json")
        receipt["evaluation"]["score"] = 0
        frozen.write(attempt / "result.json", receipt)
        frozen.write(attempt / "status.json", dict(phase="finished", **receipt))
        self.started.clear()
        summary = self.run_with(resume=True)
        self.assertEqual(self.started, [])
        self.assertEqual(summary["quarantined"], 1)
        self.assertEqual(summary["valid"], 2)

    def test_controller_restart_reconciles_finished_worker_without_an_extra_attempt(self):
        self.run_with()
        (self.out / "cases" / "task-0" / "finished.json").unlink()
        self.started.clear()
        summary = self.run_with(resume=True)
        self.assertEqual(summary["valid"], 3)
        self.assertEqual(self.started, [])
        self.assertTrue((self.out / "cases" / "task-0" / "finished.json").exists())

    def test_plan_integrity_and_protected_task_admission_before_side_effects(self):
        for key, change in [("config", {"model": "changed"}), ("benchmark", "OSWorld2"),
                            ("bundle", {"schema_version": 1, "paradigms": []}),
                            ("provenance", {"exposure": "unseen"})]:
            bad = json.loads(json.dumps(self.plan))
            bad[key] = change
            if key == "bundle":
                bad["pins"]["bundle_id"] = "0"*64
            with self.subTest(key=key), self.assertRaises(ValueError):
                frozen.validate_plan(bad)
        with patch.object(frozen, "source_digest", return_value="0"*64), self.assertRaises(ValueError):
            frozen.run(self.plan_path, self.out)
        self.assertFalse(self.out.exists())
        for rows, protected in [(self.manifest * 2, []), (self.manifest, ["task-0"])]:
            with self.assertRaises(ValueError):
                frozen.seal_plan(rows, Bundle(), {}, dataset_revision="fixture", protected_ids=protected,
                                 provenance=self.plan["provenance"])

    def test_stop_and_concurrency_bounds_apply_before_worker_calls(self):
        with self.assertRaises(ValueError):
            self.run_with(workers=4)
        (self.root / "USER-STOP").write_text("stop", encoding="utf-8")
        with self.assertRaises(InterruptedError):
            self.run_with()
        self.assertEqual(self.started, [])
        self.assertFalse(self.out.exists())

    def test_stop_beside_plan_cannot_be_bypassed_by_moving_output(self):
        with TemporaryDirectory() as separate_output:
            (self.root / "USER-STOP").write_text("stop", encoding="utf-8")
            with self.assertRaises(InterruptedError), patch.object(frozen, "Evaluator", self.evaluator()):
                frozen.run(self.plan_path, Path(separate_output) / "new")
            self.assertEqual(self.started, [])
            self.assertFalse((Path(separate_output) / "new").exists())

    def test_single_case_verification_then_resume_preserves_plan_and_attempts(self):
        summary = self.run_with(max_new_cases=1)
        self.assertEqual(summary["controller_status"], "paused")
        self.assertEqual(summary["pending"], 2)
        self.assertEqual(self.started, ["task-0"])
        self.assertEqual(summary["new_cases_dispatched"], 1)
        first_receipt = (self.out / "cases" / "task-0" / "finished.json").read_bytes()
        summary = self.run_with(resume=True, workers=3)
        self.assertEqual(summary["controller_status"], "finished")
        self.assertEqual(summary["valid"], 3)
        self.assertEqual(summary["new_cases_dispatched"], 2)
        self.assertEqual(len(self.started), 3)
        self.assertEqual((self.out / "cases" / "task-0" / "finished.json").read_bytes(), first_receipt)
        self.assertEqual(frozen._read(self.out / "plan.json"), self.plan)

    def test_same_controller_lock_is_exclusive_and_releases_after_exit(self):
        self.out.mkdir()
        with frozen.controller_lock(self.out):
            with self.assertRaises(RuntimeError):
                with frozen.controller_lock(self.out):
                    self.fail("Second controller entered")
        with frozen.controller_lock(self.out):
            pass

    def test_parallel_cases_use_distinct_roots_with_the_same_frozen_bundle(self):
        with patch.object(frozen, "Evaluator", self.evaluator(barrier=Barrier(2))):
            summary = frozen.run(self.plan_path, self.out, workers=2)
        self.assertEqual(summary["valid"], 3)
        jobs = [frozen._read(p) for p in self.out.glob("cases/*/evaluations/*/*/*/job.json")]
        self.assertEqual(len({j["output"] for j in jobs}), 3)
        self.assertTrue(all(j["bundle"] == self.plan["bundle"] for j in jobs))

    def test_shared_case_parent_exists_before_any_worker_can_start(self):
        original = frozen._evaluate
        def checked(case, *args):
            self.assertTrue(case.parent.is_dir(), "Concurrent workers must not create their shared parent")
            return original(case, *args)
        with patch.object(frozen, "_evaluate", side_effect=checked), \
                patch.object(frozen, "Evaluator", self.evaluator()):
            summary = frozen.run(self.plan_path, self.out, workers=3)
        self.assertEqual(summary["valid"], 3)


if __name__ == "__main__":
    unittest.main()
