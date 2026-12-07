"""Real optional optimizer, simulated GUI, persistent study and final comparison."""
from dataclasses import asdict
import importlib.util
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest

from hld_gui import Bundle, Feedback, Gate, Registry, Study, learn
from hld_gui.gepa import GEPAProposer

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "examples"), str(ROOT / "experiments")]
try:
    from gepa_cycle import evaluate
    from offline_cycle import fixture_proposer
    from evaluation_report import paired_report
finally:
    del sys.path[:2]


@unittest.skipUnless(importlib.util.find_spec("gepa"), "Optional GEPA is not installed")
class ProtectedGEPATests(unittest.TestCase):
    def test_real_optimizer_can_finish_frozen_study_without_reading_final_feedback(self):
        with TemporaryDirectory() as temp:
            root = Path(temp)
            splits = dict(search_train=["t1", "t2"], search_selection=["s1", "s2"],
                development=["d1", "d2"], confirmation=["c1", "c2"], test=["h1", "h2"])
            groups = {t: t for ids in splits.values() for t in ids}
            gate = Gate(min_cases=2)
            protocol = dict(dataset="synthetic-study", splits=splits, groups=groups,
                settings=dict(gate=asdict(gate), max_search_evaluations=12, max_proposals=1,
                    minibatch_size=2, seed=0, config_sha256="a"*64, source_sha256="b"*64,
                    training_manifest_sha256="c"*64, test_manifest_sha256="d"*64),
                analysis=dict(primary="paired_success_rate", invalid="report_unresolved_no_retry",
                    bootstrap_seed=0, bootstrap_samples=100), test_status="audited_unseen",
                audit_evidence="Synthetic fixtures; no benchmark independence claim")
            study = Study.create(root / "study", protocol,
                history=dict(exposed_ids=[], exposed_groups=[], source_evidence=["fixture"]))
            parent = Registry(root / "registry").initialize(Bundle())
            reflected = []
            def editor(state):
                study.claim_proposal()
                reflected.extend(item["task_id"] for item in state["training"])
                return fixture_proposer(state)
            def search(task, bundle, split):
                study.claim_evaluation(task, bundle.identity, split)
                trial, trace = evaluate(task, bundle, split)
                study.record_evaluation(trial, split)
                return trial, trace
            proposer = GEPAProposer(editor, search, training_ids=splits["search_train"],
                selection_ids=splits["search_selection"], max_evaluations=12,
                max_proposals=1, minibatch_size=2, seed=0, out=root / "search")
            result = learn(parent, [Feedback(t, {}) for t in splits["search_train"]+splits["search_selection"]],
                splits["development"], splits["confirmation"], proposer,
                lambda *args: evaluate(*args)[0], heldout_ids=splits["test"],
                task_groups=groups, gate=gate, out=root / "learning", study=study)
            self.assertTrue(result.approved, result.reason)
            self.assertTrue(set(reflected) <= set(splits["search_train"]))
            self.assertEqual(study.snapshot()["phase"], "trained")
            child = Registry(root / "registry").publish(result, expected_parent=parent.identity)
            study.begin_test(parent.identity, child.identity, "a"*64, "b"*64)
            records = []
            for task in splits["test"]:
                for split, bundle in (("baseline_test", parent), ("learned_test", child)):
                    study.claim_evaluation(task, bundle.identity, split)
                    trial, _ = evaluate(task, bundle, split)
                    study.record_evaluation(trial, split)
                    records.append(dict(split=split, evaluation=asdict(trial)))
            report = paired_report(records, splits["test"], groups, baseline_id=parent.identity,
                candidate_id=child.identity, samples=100, seed=0)
            report["complete"] = report["unresolved"] == 0
            study.finish_test(report)
            self.assertEqual(study.snapshot()["phase"], "complete")
            self.assertEqual(report["planned"], 2)
            self.assertEqual(study.snapshot()["proposals"], 1)


if __name__ == "__main__":
    unittest.main()
