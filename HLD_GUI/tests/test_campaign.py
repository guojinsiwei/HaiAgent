"""Campaign receipts and isolation contracts, without a VM or model request."""
from dataclasses import asdict
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from time import monotonic
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

from hld_gui import Evaluation, Gate, Proposal, Usage
from hld_gui.schema import Bundle, Paradigm, Step
from hld_gui.study import Study

EXPERIMENTS = Path(__file__).resolve().parents[1] / "experiments"
sys.path.insert(0, str(EXPERIMENTS))
try:
    import train_osworld as campaign
finally:
    sys.path.pop(0)


class WorkerTests(unittest.TestCase):
    def test_exhausted_protocol_guard_is_officially_scored_and_does_not_abort_batch(self):
        result = self.worker_result(protocol_failure=True)
        self.assertEqual(result["evaluation"]["status"], "complete")
        self.assertEqual(result["evaluation"]["score"], 1)
        self.assertEqual(result["finish"], "protocol_guard_exhausted_scored")
        self.assertIn("protocol_guard_exhausted", result["method_failure"])
        self.assertEqual(result["evaluation"]["usage"], dict(input_tokens=40, output_tokens=10))
        self.assertEqual(result["maintenance"]["usage"], dict(input_tokens=9, output_tokens=1))

    def test_method_recheck_exhaustion_keeps_official_zero_and_all_method_cost(self):
        result = self.worker_result(
            failure=campaign.HarnessError("host_error", "ModelFailure: role_protocol_exhausted"),
            official_score=0)
        self.assertEqual(result["evaluation"]["status"], "complete")
        self.assertEqual(result["evaluation"]["score"], 0)
        self.assertEqual(result["finish"], "role_protocol_exhausted_scored")
        self.assertEqual(result["method_failure"], "ModelFailure: role_protocol_exhausted")
        self.assertEqual(result["api_calls"], 2)
        self.assertEqual(result["role_calls"], 1)
        self.assertEqual(result["evaluation"]["usage"], dict(input_tokens=40, output_tokens=10))
        self.assertEqual(result["maintenance"]["usage"], dict(input_tokens=0, output_tokens=0))

    def test_known_call_time_and_step_limits_are_scored_without_replay(self):
        failures = [campaign.HarnessError("budget", "Episode call or time limit reached")]
        failures += [campaign.HarnessError("host_error", "ModelFailure: " + kind)
                     for kind in ("api_call_limit", "task_deadline", "step_limit")]
        for failure in failures:
            with self.subTest(failure=str(failure)):
                result = self.worker_result(failure=failure, official_score=0)
                self.assertEqual(result["evaluation"]["status"], "complete")
                self.assertEqual(result["evaluation"]["score"], 0)
                self.assertEqual(result["finish"], "resource_limit")
                self.assertIsNone(result["method_failure"])
                self.assertEqual(result["evaluation"]["usage"], dict(input_tokens=40, output_tokens=10))

    def test_unknown_gui_effect_is_retained_unscored_and_not_replayed(self):
        result = self.worker_result(failure=campaign.HarnessError("host_error",
            "RuntimeError: GUI command outcome failed or is unknown; no replay"), expect_grade=False)
        self.assertEqual(result["evaluation"]["status"], "error")
        self.assertIsNone(result["evaluation"]["score"])
        self.assertEqual(result["evaluation"]["error"], "host_error")
        self.assertEqual(result["evaluation"]["usage"], dict(input_tokens=40, output_tokens=10))
        self.assertTrue(result["cleaned"])

    def test_unknown_provider_or_maintenance_outcome_remains_unscored(self):
        for kind in ("model_transport:TimeoutError", "model_unknown_usage"):
            with self.subTest(kind=kind):
                result = self.worker_result(failure=campaign.HarnessError("host_error", "ModelFailure: " + kind),
                    method_usage=Usage(None, None), expect_grade=False)
                self.assertEqual(result["evaluation"]["status"], "error")
                self.assertIsNone(result["evaluation"]["score"])
                self.assertEqual(result["evaluation"]["usage"], dict(input_tokens=None, output_tokens=None))
                self.assertTrue(result["cleaned"])

    def test_unknown_maintenance_cost_does_not_replace_known_method_cost(self):
        result = self.worker_result(failure=campaign.HarnessError("host_error", "ModelFailure: protocol_guard_unknown"),
            protocol_failure=True, maintenance_usage=Usage(None, None), expect_grade=False)
        self.assertEqual(result["evaluation"]["status"], "error")
        self.assertIsNone(result["evaluation"]["score"])
        self.assertEqual(result["evaluation"]["usage"], dict(input_tokens=40, output_tokens=10))
        self.assertEqual(result["maintenance"]["usage"], dict(input_tokens=None, output_tokens=None))
        self.assertEqual(result["maintenance"]["unknown_requests"], 1)

    def test_error_text_mentioning_known_failure_does_not_trigger_scoring(self):
        for message in ("RuntimeError: protocol_guard_exhausted",
                        "ModelFailure: protocol_guard_exhausted: transport still unknown",
                        "ModelFailure: api_call_limit: outcome unknown"):
            with self.subTest(message=message):
                result = self.worker_result(failure=campaign.HarnessError("host_error", message),
                    expect_grade=False)
                self.assertEqual(result["evaluation"]["status"], "error")
                self.assertIsNone(result["evaluation"]["score"])

    def test_worker_keeps_usage_and_official_grade_after_success(self):
        result = self.worker_result()
        self.assertEqual(result["evaluation"]["status"], "complete")
        self.assertEqual(result["evaluation"]["score"], 1)
        self.assertEqual(result["evaluation"]["usage"], dict(input_tokens=40, output_tokens=10))
        self.assertTrue(result["cleaned"])

    def test_transport_close_failure_still_writes_measured_receipt(self):
        result = self.worker_result(transport_error=True)
        self.assertEqual(result["evaluation"]["status"], "error")
        self.assertEqual(result["evaluation"]["usage"], dict(input_tokens=40, output_tokens=10))
        self.assertTrue(result["cleaned"])

    def test_grade_failure_is_engineering_error_with_known_usage(self):
        result = self.worker_result(grading_error=True)
        self.assertEqual(result["evaluation"]["status"], "error")
        self.assertIsNone(result["evaluation"]["score"])
        self.assertEqual(result["evaluation"]["usage"]["input_tokens"], 40)

    def worker_result(self, *, transport_error=False, grading_error=False, protocol_failure=False,
                      failure=None, expect_grade=True, official_score=1, method_usage=Usage(40, 10),
                      maintenance_usage=Usage(9, 1)):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            env = SimpleNamespace(observation={}, cleaned=False)
            env.close = Mock(side_effect=lambda: setattr(env, "cleaned", True))
            env.score = Mock(side_effect=RuntimeError("grader") if grading_error else None, return_value=official_score)
            transport = SimpleNamespace(close=Mock(side_effect=RuntimeError("close") if transport_error else None))
            client = SimpleNamespace(usage=method_usage, calls=2,
                                     cached_tokens=4 if method_usage.known else None)
            host = SimpleNamespace(steps=0)
            episode = SimpleNamespace(closed=True, calls=1, deadline=monotonic()+60,
                dispatch=Mock(side_effect=failure or (campaign.HarnessError("host_error",
                    "ModelFailure: protocol_guard_exhausted") if protocol_failure else None),
                    return_value=SimpleNamespace(accepted=True)))
            maintenance = SimpleNamespace(usage=maintenance_usage, calls=1,
                cached_tokens=0 if maintenance_usage.known else None, unknown=int(not maintenance_usage.known))
            guard = SimpleNamespace(accounting=dict(api_calls=1, usage=asdict(maintenance.usage),
                cached_input_tokens=maintenance.cached_tokens, unknown_requests=maintenance.unknown, interventions=0))
            job = dict(output=str(root), campaign=str(root), task=dict(id="task", instruction="do task"),
                       bundle=Bundle().to_dict(), split="search_train",
                       config=dict(infrastructure={}, max_calls=10, task_seconds=60, max_steps=2,
                                   grading_seconds=10, protocol_guard_enabled=protocol_failure))
            campaign.write(root / "job.json", job)
            modules = {"osworld_environment": SimpleNamespace(NativeDesktop=lambda *a, **k: env),
                       "desktop_env.actions": SimpleNamespace(ACTION_SPACE=[])}
            with patch.dict(sys.modules, modules), patch.object(campaign.signal, "signal"), \
                 patch.object(campaign, "sdk", return_value=transport), \
                 patch.object(campaign, "RecordedClient", side_effect=[client, maintenance] if protocol_failure else [client]), \
                 patch.object(campaign, "ProtocolGuard", return_value=guard), \
                 patch.object(campaign, "GUIHost", return_value=host), \
                 patch.object(campaign, "Episode", return_value=episode):
                campaign.worker(root / "job.json")
            if expect_grade:
                env.score.assert_called_once_with(10)
            else:
                env.score.assert_not_called()
            # Every exit path closes the original environment; none replays work.
            episode.dispatch.assert_called_once_with("start")
            env.close.assert_called_once()
            transport.close.assert_called_once()
            return json.loads((root / "result.json").read_text())


class EvaluatorTests(unittest.TestCase):
    def test_wrong_worker_identity_is_retained_as_bound_engineering_error(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            evaluator = campaign.Evaluator(root, dict(worker_seconds=30), {"task": dict(id="task", instruction="do task")})
            def start(args, **kwargs):
                job = json.loads(Path(args[-1]).read_text())
                campaign.write(Path(job["output"]) / "result.json", dict(cleaned=True, split="wrong",
                    evaluation=dict(task_id="wrong", bundle_id=Bundle().identity, score=1,
                        usage=dict(input_tokens=10, output_tokens=2), status="complete", error=None)))
                return SimpleNamespace(wait=Mock(return_value=0))
            with patch.object(campaign.subprocess, "Popen", side_effect=start):
                trial, trace = evaluator("task", Bundle(), "baseline_test")
            self.assertEqual(trial.task_id, "task")
            self.assertEqual(trial.error, "identity_mismatch")
            self.assertEqual(trial.usage.tokens, 12)
            self.assertEqual(evaluator.records[0]["split"], "baseline_test")
            self.assertEqual(trace, {})

    def test_uncleaned_success_is_downgraded_in_return_and_persisted_ledger(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            evaluator = campaign.Evaluator(root, dict(worker_seconds=30), {"task": dict(id="task", instruction="do task")})
            def start(args, **kwargs):
                job = json.loads(Path(args[-1]).read_text())
                campaign.write(Path(job["output"]) / "result.json", dict(cleaned=False, evaluation=dict(
                    task_id="task", bundle_id=Bundle().identity, score=1, usage=dict(input_tokens=10, output_tokens=2),
                    status="complete", error=None)))
                return SimpleNamespace(wait=Mock(return_value=0))
            with patch.object(campaign.subprocess, "Popen", side_effect=start) as launches:
                trial, _ = evaluator("task", Bundle(), "search_train")
            self.assertFalse(trial.valid)
            self.assertEqual(trial.error, "cleanup_unverified")
            ledger = json.loads((root / "evaluations.jsonl").read_text())
            self.assertEqual(ledger["evaluation"]["status"], "error")
            self.assertEqual(ledger["evaluation"]["error"], "cleanup_unverified")
            launches.assert_called_once()

    def test_missing_worker_result_never_relaunches_and_keeps_unknown_usage(self):
        with TemporaryDirectory() as directory:
            evaluator = campaign.Evaluator(directory, dict(worker_seconds=30), {"task": dict(id="task", instruction="do task")})
            process = SimpleNamespace(wait=Mock(return_value=2))
            with patch.object(campaign.subprocess, "Popen", return_value=process) as launches:
                trial, _ = evaluator("task", Bundle(), "search_train")
            self.assertEqual(trial.error, "missing_worker_receipt")
            self.assertFalse(trial.usage.known)
            launches.assert_called_once()

    def test_timeout_signals_existing_worker_and_holds_without_replay(self):
        with TemporaryDirectory() as directory:
            evaluator = campaign.Evaluator(directory, dict(worker_seconds=30), {"task": dict(id="task", instruction="do task")})
            process = SimpleNamespace(pid=42, send_signal=Mock(), wait=Mock(side_effect=subprocess.TimeoutExpired("worker", 30)))
            with patch.object(campaign.subprocess, "Popen", return_value=process) as launches:
                with self.assertRaises(RuntimeError):
                    evaluator("task", Bundle(), "search_train")
            launches.assert_called_once()
            process.send_signal.assert_called_once()
            holds = list(Path(directory).rglob("worker-hold.json"))
            self.assertEqual(len(holds), 1)


def plan_fixture(root, *, status="audited_unseen"):
    """Synthetic IDs and payloads; no benchmark independence claim is made."""
    splits = dict(search_train=["train"], search_selection=["selection"],
        development=["dev1", "dev2"], confirmation=["confirm1", "confirm2"],
        test=["heldout-a", "heldout-b"])
    rows = [dict(id=t, group="family-" + t, task=dict(id=t,
        instruction=("SEALED_CONTENT " if split == "test" else "Do ") + t))
        for split, ids in splits.items() for t in ids]
    visible = [row for row in rows if row["id"] not in splits["test"]]
    hidden = [row for row in rows if row["id"] in splits["test"]]
    config = dict(model="fixture", proposal_max_tokens=20, request_timeout=1)
    protocol = dict(dataset="synthetic-campaign-fixture-v1", splits=splits,
        groups={row["id"]: row["group"] for row in rows},
        settings=dict(gate=asdict(Gate(min_cases=2)), max_search_evaluations=8,
            max_proposals=1, minibatch_size=1, seed=0, config_sha256=campaign.digest(config),
            source_sha256=campaign.source_digest(), training_manifest_sha256=campaign.digest(visible),
            test_manifest_sha256=campaign.digest(hidden)),
        analysis=dict(primary="paired_success_rate", invalid="report_unresolved_no_retry",
            bootstrap_seed=0, bootstrap_samples=100), test_status=status,
        audit_evidence="Synthetic test fixture, not an audit of benchmark history")
    study = Study.create(root / "study", protocol,
        history=dict(exposed_ids=[], exposed_groups=[], source_evidence=["synthetic fixture"]))
    plan = dict(study_root=str(study.root), study_id=study.identity, manifest=visible, config=config)
    campaign.write(root / "campaign.json", plan)
    campaign.write(root / "sealed.json", hidden)
    return study, plan


class CampaignPlanTests(unittest.TestCase):
    def setUp(self):
        self.temp = TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.study, self.plan = plan_fixture(self.root)

    def assert_rejected_before_effects(self):
        campaign.write(self.root / "campaign.json", self.plan)
        with patch.object(campaign, "sdk") as provider, patch.object(campaign, "Evaluator") as evaluator:
            with self.assertRaises((ValueError, InterruptedError)):
                campaign.run(self.root / "campaign.json", self.root / "run")
            provider.assert_not_called()
            evaluator.assert_not_called()

    def test_frozen_manifest_passes_without_opening_sealed_payload(self):
        (self.root / "sealed.json").unlink()
        self.assertEqual(campaign.validate_plan(self.plan).identity, self.study.identity)

    def test_legacy_campaign_is_rejected_before_any_effect(self):
        self.plan = dict(config={}, manifest={}, test_ids=[])
        self.assert_rejected_before_effects()

    def test_test_payload_cannot_be_inserted_into_training_manifest(self):
        self.plan["manifest"].extend(json.loads((self.root / "sealed.json").read_text()))
        self.assert_rejected_before_effects()

    def test_changed_model_resource_config_fails_before_provider(self):
        self.plan["config"]["model"] = "another-model"
        self.assert_rejected_before_effects()

    def test_changed_source_fails_before_provider(self):
        with patch.object(campaign, "source_digest", return_value="0" * 64):
            self.assert_rejected_before_effects()

    def test_changed_training_task_payload_fails_before_provider(self):
        self.plan["manifest"][0]["task"]["instruction"] = "new task contents"
        self.assert_rejected_before_effects()

    def test_wrong_identity_or_duplicate_payload_fails_before_provider(self):
        self.plan["manifest"][0]["task"]["id"] = "another-id"
        self.assert_rejected_before_effects()
        self.plan["manifest"][0]["task"]["id"] = "train"
        self.plan["manifest"].append(self.plan["manifest"][0])
        self.assert_rejected_before_effects()

    def test_user_stop_still_blocks_the_prepared_study(self):
        (self.study.root / "USER-STOP").write_text("User explicitly stopped")
        self.assert_rejected_before_effects()

    def test_low_level_learning_preflight_does_not_consume_study_on_bad_local_inputs(self):
        from hld_gui import Feedback, learn
        protocol = self.study.protocol
        splits = protocol["splits"]
        propose, evaluate = Mock(), Mock()
        args = dict(parent=Bundle(), training=[Feedback(t, {}) for t in splits["search_train"]+splits["search_selection"]],
            development=splits["development"], confirmation=splits["confirmation"], propose=propose,
            evaluate=evaluate, gate=Gate(**protocol["settings"]["gate"]), task_groups=protocol["groups"], study=self.study)
        with self.assertRaisesRegex(ValueError, "Heldout"):
            learn(**args)
        self.assertEqual(self.study.snapshot()["phase"], "prepared")
        with self.assertRaises(FileExistsError):
            learn(**args, heldout_ids=splits["test"], out=self.root)
        self.assertEqual(self.study.snapshot()["phase"], "prepared")
        propose.assert_not_called()
        evaluate.assert_not_called()


class PublicationBoundaryTests(unittest.TestCase):
    def setUp(self):
        self.temp = TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.child = Bundle((Paradigm("recover", "step", (Step("monitor"), Step("solver")),
            when={"route_blocked": True}),))
        self.reject = self.test_fault = False
        self.instances = []
        owner = self

        class FixedEvaluator:
            def __init__(self, root, config, tasks, **kwargs):
                self.records, self.tasks = [], tasks
                owner.instances.append(self)

            def __call__(self, task_id, bundle, split):
                owner.assertIn(task_id, self.tasks)
                child = bundle.identity == owner.child.identity
                bad = owner.test_fault and split == "baseline_test"
                score = 0 if owner.reject and split == "confirmation" and child else 1
                trial = Evaluation(task_id, bundle.identity, None if bad else score,
                    Usage(20, None) if bad else Usage(70 if child else 90, 10),
                    "error" if bad else "complete", "provider_error" if bad else None)
                self.records.append(dict(split=split, evaluation=asdict(trial), api_calls=2,
                    cached_input_tokens=0, cleaned=True))
                return trial, {}

        self.proposer = Mock(return_value=Proposal(self.child.to_dict(), "Recover blocked routes", Usage(2, 1)))
        self.sdk = Mock()
        for patcher in (patch.object(campaign, "Evaluator", FixedEvaluator),
                        patch.object(campaign, "GEPAProposer", return_value=self.proposer),
                        patch.object(campaign, "OpenAIProposer"), patch.object(campaign, "sdk", self.sdk)):
            patcher.start()
            self.addCleanup(patcher.stop)

    def prepare(self, status="audited_unseen"):
        self.study, self.plan = plan_fixture(self.root, status=status)
        self.config = self.root / "campaign.json"
        self.trained = self.root / "trained"
        self.sealed = self.root / "sealed.json"

    def final(self, name="test"):
        return campaign.final_test(self.config, self.trained, self.sealed, self.root / name)

    def test_real_learn_freezes_publishes_then_separate_test_has_no_feedback_path(self):
        self.prepare()
        self.assertEqual(campaign.run(self.config, self.trained), 0)
        state = self.study.snapshot()
        self.assertEqual(state["phase"], "trained")
        self.assertEqual(state["final_id"], self.child.identity)
        self.assertNotIn("heldout", json.dumps(self.proposer.call_args.args[0]))
        self.assertNotIn("SEALED_CONTENT", json.dumps(self.proposer.call_args.args[0]))
        self.assertTrue(all(not row["split"].endswith("_test") for row in self.instances[0].records))
        self.assertTrue(set(self.instances[0].tasks).isdisjoint(self.study.protocol["splits"]["test"]))
        before = (self.trained / "learned/active.json").read_bytes()
        with patch.object(campaign.Registry, "publish", side_effect=AssertionError("test cannot publish")):
            self.assertEqual(self.final(), 0)
        self.assertEqual(self.study.snapshot()["phase"], "complete")
        self.assertEqual((self.trained / "learned/active.json").read_bytes(), before)
        report = json.loads((self.root / "test/report.json").read_text())
        self.assertTrue(report["complete"])
        self.assertEqual(report["planned"], 2)
        self.assertEqual(report["complete_pairs"], 2)
        self.proposer.assert_called_once()
        self.sdk.assert_not_called()

    def test_rejected_candidate_freezes_original_as_final_control(self):
        self.prepare()
        self.reject = True
        self.assertEqual(campaign.run(self.config, self.trained), 2)
        self.assertEqual(self.study.snapshot()["final_id"], Bundle().identity)
        self.assertEqual(campaign.Registry(self.trained / "learned").pin().identity, Bundle().identity)
        self.assertEqual(self.final(), 0)
        report = json.loads((self.root / "test/report.json").read_text())
        self.assertFalse(report["candidate_changed"])
        self.assertEqual(report["paired"]["success_rate_delta"], 0)

    def test_new_output_cannot_restart_learning_or_reuse_consumed_test(self):
        self.prepare()
        campaign.run(self.config, self.trained)
        with self.assertRaisesRegex(ValueError, "claimed"):
            campaign.run(self.config, self.root / "second-training")
        self.assertEqual(self.final(), 0)
        previous_attempts = sum(len(e.records) for e in self.instances)
        with self.assertRaises(ValueError):
            self.final("second-test")
        self.assertEqual(sum(len(e.records) for e in self.instances), previous_attempts)
        self.proposer.assert_called_once()
        self.sdk.assert_not_called()

    def test_unverified_holdout_is_blocked_before_payload_is_opened(self):
        self.prepare("unverified")
        campaign.run(self.config, self.trained)
        self.sealed.unlink()
        with self.assertRaisesRegex(ValueError, "unverified"):
            self.final()
        self.assertEqual(self.study.snapshot()["phase"], "trained")

    def test_changed_sealed_payload_cannot_run(self):
        self.prepare()
        campaign.run(self.config, self.trained)
        rows = json.loads(self.sealed.read_text())
        rows[0]["task"]["instruction"] = "tampered"
        campaign.write(self.sealed, rows)
        before = len(self.instances)
        with self.assertRaisesRegex(ValueError, "commitment"):
            self.final()
        self.assertEqual(len(self.instances), before)

    def test_final_engineering_failure_keeps_unknown_cost_and_unresolved_tasks(self):
        self.prepare()
        campaign.run(self.config, self.trained)
        self.test_fault = True
        self.assertEqual(self.final(), 2)
        report = json.loads((self.root / "test/report.json").read_text())
        self.assertFalse(report["complete"])
        self.assertEqual(report["unresolved"], 2)
        self.assertEqual(report["arms"]["baseline_test"]["invalid"], 1)
        costs = report["arms"]["baseline_test"]["all_observed_costs"]
        self.assertEqual(costs["known_tokens"], 20)
        self.assertEqual(costs["unknown_token_runs"], 1)
        self.assertIsNone(costs["total_tokens"])
        self.assertIsNone(report["inference"])
        self.assertEqual(self.study.snapshot()["phase"], "incomplete")
        with self.assertRaises(ValueError):
            self.final("retry")

    def test_user_stop_after_training_blocks_final_before_payload_is_opened(self):
        self.prepare()
        campaign.run(self.config, self.trained)
        (self.trained / "USER-STOP").write_text("stop")
        self.sealed.unlink()
        with self.assertRaises(InterruptedError):
            self.final()

    def test_publication_failure_cannot_implicitly_start_test(self):
        self.prepare()
        with patch.object(campaign.Registry, "publish", side_effect=RuntimeError("publication failed")):
            with self.assertRaisesRegex(RuntimeError, "publication failed"):
                campaign.run(self.config, self.trained)
        self.assertTrue(all(not row["split"].endswith("_test") for row in self.instances[0].records))


if __name__ == "__main__":
    unittest.main()
