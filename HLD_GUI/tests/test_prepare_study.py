"""Preparation must not turn historical data into certified unseen evidence."""
import hashlib
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from hld_gui import Study

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "experiments"))
try:
    import prepare_study
    import train_osworld
finally:
    sys.path.pop(0)


class PreparationTests(unittest.TestCase):
    def setUp(self):
        self.temp = TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.out = self.root / "prepared"
        self.rows = [dict(id=t, group=t, sha256="a"*64,
            task=dict(id=t, instruction="SECRET_HELDOUT" if t == "test" else "development"))
            for t in ("train", "select", "dev", "confirm", "test")]
        train_osworld.write(self.root / "tasks.json", {"tasks": self.rows})
        reservation = dict(content_source="tasks.json", pool_sha256="b"*64,
            content_sha256=hashlib.sha256((self.root / "tasks.json").read_bytes()).hexdigest(),
            task_ids=["test"], metadata=[{k: self.rows[-1][k] for k in ("id", "group", "sha256")}],
            groups={"test": "test"}, status="unverified", limitations=["Synthetic unverified history"])
        campaign = dict(search_train=["train"], search_selection=["select"],
            manifest=dict(tasks=self.rows, development=["dev"], confirmation=["confirm"]),
            config={}, gate=dict(min_cases=1), max_search_evaluations=8, max_proposals=1,
            minibatch_size=1, seed=0)
        history = dict(exposed_ids=["train"], exposed_groups=["train"], source_evidence=[{"source": "synthetic"}])
        for name, value in (("reservation", reservation), ("history", history), ("campaign", campaign)):
            train_osworld.write(self.root / (name+".json"), value)

    def prepare(self):
        return prepare_study.prepare(self.root / "campaign.json", self.root / "reservation.json",
            self.root / "history.json", self.root, self.out)

    def test_preparation_seals_payload_preserves_unverified_and_stopped_state(self):
        summary = self.prepare()
        self.assertFalse(summary["final_test_admitted"])
        self.assertEqual(summary["test_status"], "unverified")
        self.assertTrue((self.out / "USER-STOP").exists())
        learning = (self.out / "learning/campaign.json").read_text()
        self.assertNotIn("SECRET_HELDOUT", learning)
        self.assertNotIn('"test"', learning)
        self.assertIn("SECRET_HELDOUT", (self.out / "evaluator-only/tasks.json").read_text())
        study = Study(self.out / "study")
        self.assertEqual(study.snapshot()["phase"], "prepared")
        train_osworld.validate_plan(json.loads(learning))
        with patch.object(train_osworld, "sdk") as sdk, self.assertRaises(InterruptedError):
            train_osworld.run(self.out / "learning/campaign.json", self.out / "run")
        sdk.assert_not_called()
        with self.assertRaises(FileExistsError):
            self.prepare()

    def test_changed_content_source_fails_before_creating_prepared_directory(self):
        (self.root / "tasks.json").write_text("{}")
        with self.assertRaisesRegex(ValueError, "audit"):
            self.prepare()
        self.assertFalse(self.out.exists())

    def test_new_study_freezes_explicit_host_defaults_and_rejects_drift(self):
        original = (self.root / "campaign.json").read_bytes()
        self.prepare()
        plan = prepare_study.read(self.out / "learning/campaign.json")
        self.assertEqual(plan["config"], dict(task_memory_enabled=True, memory_capacity=32,
            memory_recall=4, role_protocol_retries=1, role_output_mode="json_object"))
        self.assertEqual((self.root / "campaign.json").read_bytes(), original)
        study = Study(self.out / "study")
        self.assertEqual(study.protocol["settings"]["config_sha256"],
                         train_osworld.digest(plan["config"]))
        with patch.object(train_osworld, "source_digest", return_value="0" * 64):
            with self.assertRaisesRegex(ValueError, "after protocol freeze"):
                train_osworld.validate_plan(plan)
        plan["config"]["task_memory_enabled"] = False
        with self.assertRaisesRegex(ValueError, "after protocol freeze"):
            train_osworld.validate_plan(plan)

    def test_new_study_preserves_explicit_memory_ablation_and_output_mode(self):
        path = self.root / "campaign.json"
        campaign = prepare_study.read(path)
        campaign["config"] = dict(task_memory_enabled=False, role_protocol_retries=0,
                                  role_output_mode="text", memory_recall=2)
        train_osworld.write(path, campaign)
        self.prepare()
        config = prepare_study.read(self.out / "learning/campaign.json")["config"]
        self.assertEqual(config, dict(task_memory_enabled=False, memory_capacity=32,
            memory_recall=2, role_protocol_retries=0, role_output_mode="text"))

    def test_known_test_exposure_cannot_be_certified_by_partitioning(self):
        train_osworld.write(self.root / "history.json", dict(exposed_ids=["test"],
            exposed_groups=["test"], source_evidence=["prior diagnostic"] ))
        with self.assertRaisesRegex(ValueError, "regression"):
            self.prepare()
        self.assertFalse(self.out.exists())


if __name__ == "__main__":
    unittest.main()
