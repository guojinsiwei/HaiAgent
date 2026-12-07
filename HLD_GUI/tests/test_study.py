"""Admission tests use deterministic callbacks, no provider or desktop."""
from dataclasses import asdict
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock

from hld_gui import Bundle, Evaluation, Feedback, Gate, Proposal, Usage, learn
from hld_gui.schema import Paradigm, Step
from hld_gui.study import Study


def protocol_fixture(status="audited_unseen"):
    splits = {name: [task] for name, task in zip(
        ("search_train", "search_selection", "development", "confirmation", "test"),
        ("train", "selection", "dev", "confirm", "heldout"))}
    return dict(dataset="synthetic-fixture-v1", splits=splits,
        groups={t: "family-" + t for tasks in splits.values() for t in tasks},
        settings=dict(gate=asdict(Gate(min_cases=1)), max_search_evaluations=4,
                      max_proposals=2, minibatch_size=1, seed=0,
                      config_sha256="a"*64, source_sha256="b"*64,
                      training_manifest_sha256="c"*64, test_manifest_sha256="d"*64),
        analysis=dict(primary="paired_success_rate", invalid="report_unresolved_no_retry",
                      bootstrap_seed=0, bootstrap_samples=100),
        test_status=status, audit_evidence="Synthetic fixtures, never benchmark evidence")


def history_fixture():
    return dict(exposed_ids=[], exposed_groups=[], source_evidence=["synthetic audit"])


def child_bundle():
    return Bundle((Paradigm("recover", "step", (Step("monitor"), Step("solver")),
                            when={"route_blocked": True}),))


class StudyTests(unittest.TestCase):
    def setUp(self):
        self.tmp = TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name) / "study"
        self.parent, self.child = Bundle(), child_bundle()

    def create(self, status="audited_unseen"):
        return Study.create(self.root, protocol_fixture(status), history=history_fixture())

    def start(self, study):
        study.begin_learning(self.parent.identity, ["train", "selection"], ["dev"], ["confirm"],
                             asdict(Gate(min_cases=1)))

    def learn(self, study, *, propose=None, evaluate=None, out=None):
        return learn(self.parent, [Feedback("train", {}), Feedback("selection", {})], ["dev"], ["confirm"],
            propose or (lambda state: Proposal(self.child.to_dict(), "Recover blocked routes", Usage(2, 1))),
            evaluate or (lambda task, bundle, split: Evaluation(task, bundle.identity, 1,
                         Usage(80 if bundle.identity == self.parent.identity else 50, 10))),
            gate=Gate(min_cases=1), heldout_ids=["heldout"],
            task_groups=protocol_fixture()["groups"], study=study, out=out)

    def start_test(self, study):
        state = study.snapshot()
        study.begin_test(state["baseline_id"], state["final_id"], "a"*64, "b"*64)

    def test_protocol_history_and_returned_views_cannot_silently_change_rules(self):
        study = self.create()
        original = study.identity
        study.protocol["settings"]["max_proposals"] = 999
        study.snapshot()["phase"] = "complete"
        self.assertEqual(study.identity, original)
        self.assertEqual(study.protocol["settings"]["max_proposals"], 2)
        record = json.loads((self.root / "protocol.json").read_text())
        record["protocol"]["settings"]["max_proposals"] = 999
        (self.root / "protocol.json").write_text(json.dumps(record))
        with self.assertRaisesRegex(ValueError, "changed"):
            Study(self.root)

    def test_cannot_overwrite_a_study_or_claim_learning_again_with_new_output(self):
        study = self.create()
        self.learn(study, out=Path(self.tmp.name) / "first")
        with self.assertRaises(FileExistsError):
            self.create()
        proposer = Mock()
        with self.assertRaisesRegex(ValueError, "already"):
            self.learn(Study(self.root), propose=proposer, out=Path(self.tmp.name) / "second")
        proposer.assert_not_called()

    def test_task_family_overlap_and_partial_gate_are_rejected_at_seal(self):
        for fault in ("identity", "family", "gate", "hash", "extra"):
            with self.subTest(fault=fault):
                protocol = protocol_fixture()
                if fault == "identity":
                    protocol["splits"]["test"] = ["train"]
                elif fault == "family":
                    protocol["groups"]["heldout"] = protocol["groups"]["selection"]
                elif fault == "gate":
                    protocol["settings"]["gate"] = {"min_cases": 1}
                elif fault == "hash":
                    protocol["settings"]["test_manifest_sha256"] = "not-a-hash"
                else:
                    protocol["task_contents"] = {"heldout": "answer"}
                with self.assertRaises(ValueError):
                    Study.create(self.root, protocol, history=history_fixture())

    def test_prior_task_or_family_contact_cannot_be_labelled_unseen(self):
        for key, value in (("exposed_ids", "heldout"), ("exposed_groups", "family-heldout")):
            with self.subTest(key=key):
                history = history_fixture()
                history[key].append(value)
                with self.assertRaisesRegex(ValueError, "regression"):
                    Study.create(self.root, protocol_fixture(), history=history)
        history["source_evidence"].append("prior diagnosis")
        study = Study.create(self.root, protocol_fixture("regression"), history=history)
        self.assertEqual(study.protocol["test_status"], "regression")

    def test_unseen_requires_documented_audit_and_unverified_cannot_run_test(self):
        protocol = protocol_fixture()
        protocol["audit_evidence"] = ""
        with self.assertRaises(ValueError):
            Study.create(self.root, protocol, history=history_fixture())
        study = self.create("unverified")
        self.assertTrue(self.learn(study).approved)
        with self.assertRaisesRegex(ValueError, "unverified"):
            self.start_test(study)

    def test_protocol_mismatch_and_test_in_training_fail_before_callbacks(self):
        study = self.create()
        with self.assertRaises(ValueError):
            study.begin_learning(self.parent.identity, ["train", "heldout"], ["dev"], ["confirm"],
                                 asdict(Gate(min_cases=1)))
        self.start(study)
        with self.assertRaises(ValueError):
            study.claim_evaluation("heldout", self.parent.identity, "search_train")
        self.assertEqual(study.snapshot()["claims"], [])

    def test_proposal_and_actual_trial_allowances_persist_across_instances(self):
        study = self.create()
        self.start(study)
        for _ in range(2):
            Study(self.root).claim_proposal()
        with self.assertRaises(ValueError):
            study.claim_proposal()
        for _ in range(4):
            study.claim_evaluation("train", self.parent.identity, "search_train")
            study.record_evaluation(Evaluation("train", self.parent.identity, 0, Usage(8, 2)), "search_train")
        with self.assertRaises(ValueError):
            Study(self.root).claim_evaluation("selection", self.parent.identity, "search_selection")
        self.assertEqual(len(study.snapshot()["claims"]), 4)

    def test_claim_survives_crash_and_unknown_request_is_never_replayed(self):
        study = self.create()
        self.start(study)
        study.claim_evaluation("train", self.parent.identity, "search_train")
        reopened = Study(self.root)
        with self.assertRaisesRegex(ValueError, "unknown"):
            reopened.claim_evaluation("train", self.parent.identity, "search_train")
        self.assertIsNone(reopened.snapshot()["claims"][0]["evaluation"])

    def test_unclaimed_or_duplicate_receipts_cannot_change_evidence(self):
        study = self.create()
        self.start(study)
        trial = Evaluation("train", self.parent.identity, 0, Usage(10, 2))
        with self.assertRaises(ValueError):
            study.record_evaluation(trial, "search_train")
        study.claim_evaluation("train", self.parent.identity, "search_train")
        study.record_evaluation(trial, "search_train")
        with self.assertRaises(ValueError):
            study.record_evaluation(trial, "search_train")

    def test_release_requires_frozen_candidate_and_rejects_repeated_pair(self):
        study = self.create()
        self.start(study)
        with self.assertRaises(ValueError):
            study.claim_evaluation("dev", self.child.identity, "development")
        study.freeze_candidate(self.child.identity, "Fewer redundant calls")
        with self.assertRaises(ValueError):
            study.freeze_candidate(self.parent.identity, "Changed mind")
        study.claim_evaluation("dev", self.child.identity, "development")
        with self.assertRaises(ValueError):
            Study(self.root).claim_evaluation("dev", self.child.identity, "development")
        with self.assertRaises(ValueError):
            study.claim_evaluation("train", self.child.identity, "search_train")

    def test_real_learning_chain_freezes_approved_version_without_test_feedback(self):
        study = self.create()
        state_seen = []
        def propose(state):
            state_seen.append(state)
            return Proposal(self.child.to_dict(), "Fewer redundant calls", Usage(2, 1))
        result = self.learn(study, propose=propose)
        self.assertTrue(result.approved)
        state = study.snapshot()
        self.assertEqual(state["phase"], "trained")
        self.assertEqual(state["final_id"], self.child.identity)
        self.assertEqual(len(state["claims"]), 4)
        self.assertNotIn("heldout", json.dumps(state_seen))
        self.assertEqual(state["learning_result"]["candidate_id"], self.child.identity)

    def test_unchanged_search_freezes_control_for_final_comparison(self):
        study = self.create()
        result = self.learn(study, propose=lambda _: Proposal(self.parent.to_dict(), "No change", Usage(2, 1)))
        self.assertFalse(result.approved)
        self.assertEqual(study.snapshot()["final_id"], self.parent.identity)
        self.start_test(study)
        for split in ("baseline_test", "learned_test"):
            study.claim_evaluation("heldout", self.parent.identity, split)
            study.record_evaluation(Evaluation("heldout", self.parent.identity, 1, Usage(8, 2)), split)
        study.finish_test({"complete": True})
        self.assertEqual(study.snapshot()["phase"], "complete")

    def test_engineering_failure_preserves_control_but_cannot_be_final_comparison(self):
        study = self.create()
        result = self.learn(study, propose=Mock(side_effect=RuntimeError("provider failed")))
        self.assertFalse(result.approved)
        self.assertEqual(study.snapshot()["final_id"], self.parent.identity)
        with self.assertRaisesRegex(ValueError, "engineering"):
            self.start_test(study)

    def test_recorded_engineering_failure_cannot_be_replayed_or_enter_final_test(self):
        study = self.create()
        result = self.learn(study, evaluate=lambda t, b, s: Evaluation(t, b.identity,
            None, Usage(50, 2), "error", "protocol"))
        self.assertFalse(result.approved)
        with self.assertRaisesRegex(ValueError, "Invalid learning"):
            self.start_test(study)

    def test_confirmation_cannot_be_peeked_before_development_passes(self):
        study = self.create()
        self.start(study)
        study.freeze_candidate(self.child.identity, "Fewer redundant calls")
        with self.assertRaisesRegex(ValueError, "before development"):
            study.claim_evaluation("confirm", self.child.identity, "confirmation")

    def test_no_change_proposal_can_finish_without_frozen_changed_candidate(self):
        study = self.create()
        result = self.learn(study, propose=lambda _: Proposal(self.parent.to_dict(), "No change", Usage(1, 1)))
        self.assertEqual(result.reason, "unchanged_candidate")
        self.assertEqual(study.snapshot()["phase"], "trained")

    def test_changed_final_arm_code_or_configuration_never_starts_test(self):
        study = self.create()
        with self.assertRaises(ValueError):
            study.begin_test(self.parent.identity, self.child.identity, "a"*64, "b"*64)
        self.learn(study)
        for args in ((self.parent.identity, self.parent.identity, "a"*64, "b"*64),
                     (self.parent.identity, self.child.identity, "c"*64, "b"*64),
                     (self.parent.identity, self.child.identity, "a"*64, "c"*64)):
            with self.subTest(args=args), self.assertRaises(ValueError):
                study.begin_test(*args)
        self.assertEqual(study.snapshot()["phase"], "trained")

    def test_final_test_is_once_only_and_requires_complete_evidence(self):
        study = self.create()
        self.learn(study)
        self.start_test(study)
        with self.assertRaises(ValueError):
            self.start_test(Study(self.root))
        study.claim_evaluation("heldout", self.parent.identity, "baseline_test")
        with self.assertRaises(ValueError):
            study.finish_test({"complete": True})
        study.record_evaluation(Evaluation("heldout", self.parent.identity, 1, Usage(8, 2)), "baseline_test")
        study.claim_evaluation("heldout", self.child.identity, "learned_test")
        study.record_evaluation(Evaluation("heldout", self.child.identity, 1, Usage(6, 2)), "learned_test")
        study.finish_test({"complete": True})
        with self.assertRaises(ValueError):
            study.claim_evaluation("heldout", self.child.identity, "learned_test")
        self.assertEqual(study.snapshot()["phase"], "complete")

    def test_engineering_invalid_test_stays_unresolved_and_cannot_be_retried(self):
        study = self.create()
        self.learn(study)
        self.start_test(study)
        study.claim_evaluation("heldout", self.parent.identity, "baseline_test")
        trial = Evaluation("heldout", self.parent.identity, None, Usage(None, 2), "error", "transport")
        study.record_evaluation(trial, "baseline_test")
        with self.assertRaises(ValueError):
            study.claim_evaluation("heldout", self.parent.identity, "baseline_test")
        study.finish_test({"complete": False, "unresolved": 1})
        self.assertEqual(study.snapshot()["phase"], "incomplete")
        self.assertIsNone(study.snapshot()["claims"][-1]["evaluation"]["score"])
        with self.assertRaises(ValueError):
            self.start_test(study)

    def test_recorded_human_exposure_blocks_learning_or_test_but_keeps_audit(self):
        study = self.create()
        study.expose(["train"], "training diagnosis")
        self.learn(study)
        study.expose(["heldout"], "human viewed final task")
        self.assertTrue(study.snapshot()["exposures"][-1]["touches_test"])
        with self.assertRaisesRegex(ValueError, "exposed"):
            self.start_test(study)

    def test_stale_lock_is_not_removed_or_bypassed_automatically(self):
        study = self.create()
        (self.root / "study.lock").write_text("unknown owner")
        with self.assertRaises(RuntimeError):
            self.start(study)
        self.assertTrue((self.root / "study.lock").exists())

    def test_provenance_can_be_audited_after_learning_without_retraining_or_mutating_protocol(self):
        study = self.create("unverified")
        frozen = (self.root / "protocol.json").read_bytes()
        identity = study.identity
        self.learn(study)
        result = study.snapshot()["learning_result"]
        with self.assertRaisesRegex(ValueError, "unverified"):
            self.start_test(study)
        study.resolve_test_provenance("audited_unseen", "custodian/audit-receipt.json")
        self.assertEqual(study.test_status, "audited_unseen")
        self.assertEqual(study.protocol["test_status"], "unverified")
        self.assertEqual((self.root / "protocol.json").read_bytes(), frozen)
        self.assertEqual(study.identity, identity)
        self.assertEqual(study.snapshot()["learning_result"], result)
        self.start_test(study)
        self.assertEqual(study.snapshot()["phase"], "testing")

    def test_provenance_resolution_is_once_only_and_cannot_run_during_learning(self):
        study = self.create("unverified")
        self.start(study)
        with self.assertRaisesRegex(ValueError, "outside learning"):
            study.resolve_test_provenance("audited_unseen", "audit.json")
        # A separate fresh fixture is resolved before any learning.
        other = Study.create(Path(self.tmp.name) / "other", protocol_fixture("unverified"),
                             history=history_fixture())
        other.resolve_test_provenance("regression", "historical-use-audit.json")
        with self.assertRaisesRegex(ValueError, "once"):
            other.resolve_test_provenance("audited_unseen", "changed-my-mind.json")
        self.assertEqual(other.test_status, "regression")

    def test_provenance_cannot_upgrade_known_task_family_or_live_contact(self):
        for contact in (dict(exposed_ids=["heldout"]), dict(exposed_groups=["family-heldout"])):
            with self.subTest(contact=contact):
                root = Path(self.tmp.name) / next(iter(contact))
                study = Study.create(root, protocol_fixture("unverified"), history=history_fixture())
                with self.assertRaisesRegex(ValueError, "Known test contact"):
                    study.resolve_test_provenance("audited_unseen", "history.json", **contact)
                study.resolve_test_provenance("regression", "history.json", **contact)
                self.assertEqual(study.test_status, "regression")
                self.assertEqual(study.snapshot()["provenance_audit"][next(iter(contact))], next(iter(contact.values())))
        study = self.create("unverified")
        study.expose(["heldout"], "developer opened sealed task")
        with self.assertRaisesRegex(ValueError, "Known test contact"):
            study.resolve_test_provenance("audited_unseen", "audit.json")
        study.resolve_test_provenance("regression", "exposure.json")
        with self.assertRaisesRegex(ValueError, "exposed"):
            self.start(study)

    def test_provenance_requires_evidence_and_cannot_relabel_an_already_certified_study(self):
        study = self.create("unverified")
        for status, evidence in (("audited_unseen", ""), ("unverified", "audit.json")):
            with self.assertRaises(ValueError):
                study.resolve_test_provenance(status, evidence)
        other = Study.create(Path(self.tmp.name) / "other", protocol_fixture(), history=history_fixture())
        with self.assertRaises(ValueError):
            other.resolve_test_provenance("regression", "new-audit.json")

    def test_test_preflight_is_read_only_and_begin_atomically_rechecks(self):
        study = self.create()
        with self.assertRaises(ValueError):
            study.check_test(self.parent.identity, self.child.identity, "a"*64, "b"*64)
        self.learn(study)
        state_bytes = (self.root / "state.json").read_bytes()
        for _ in range(2):
            study.check_test(self.parent.identity, self.child.identity, "a"*64, "b"*64)
        self.assertEqual((self.root / "state.json").read_bytes(), state_bytes)
        study.expose(["heldout"], "exposure between preflight and begin")
        with self.assertRaisesRegex(ValueError, "exposed"):
            self.start_test(study)


if __name__ == "__main__":
    unittest.main()
