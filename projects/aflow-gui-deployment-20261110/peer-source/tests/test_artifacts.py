"""Integration assertions over the actual browser/isolated-worker delivery artifacts."""
import json
from pathlib import Path
import shutil
import tempfile
import unittest
from common.freeze import verify_frozen
from common.records import ROOT, digest, load


@unittest.skipUnless((ROOT/"artifacts/frozen-final/frozen.json").exists(), "generate the end-to-end artifacts first")
class DeliveryArtifactTests(unittest.TestCase):
    def test_independent_selection_really_uses_round_two(self):
        run=ROOT/"artifacts/offline-final"
        self.assertEqual(load(run/"selection.json")["best_candidate"],2)
        self.assertNotEqual(digest(run/"workflows/round_1/graph.py"),digest(run/"workflows/round_2/graph.py"))
        improved=load(run/"workflows/round_2/experience.json")
        declined=load(run/"workflows/round_3/experience.json")
        self.assertTrue(improved["succeed"])
        self.assertFalse(declined["succeed"])
        self.assertGreater(declined["after"],0)

    def test_no_model_request_or_budget_episode_is_missing(self):
        run=ROOT/"artifacts/offline-final"
        events=[json.loads(x) for x in (run/"ledger.jsonl").read_text().splitlines()]
        reserved={x["request_id"] for x in events if x["event"]=="request_reserved"}
        outcomes={x["request_id"] for x in events if x["event"]=="model_outcome"}
        self.assertEqual(reserved,outcomes)
        meta=load(run/"run.json")
        self.assertEqual(meta["budget"]["calls"],len(outcomes))
        self.assertEqual(meta["budget"]["episodes"],12)
        self.assertEqual(len(list(run.glob("**/result.json"))),12)
        self.assertTrue(meta["simulated"])

    def test_real_screenshots_and_action_coverage_with_fresh_environments(self):
        run=ROOT/"artifacts/offline-final"
        originals=list(run.glob("**/initial.png"))
        self.assertEqual(len(originals),12)
        self.assertEqual(len({digest(p) for p in originals}),1)
        episode=run/"workflows/round_2/optimization/repeat_0/practice-opt-1"
        self.assertNotEqual(digest(episode/"initial.png"),digest(episode/"final.png"))
        events=[json.loads(x) for x in (episode/"events.jsonl").read_text().splitlines()]
        actions={x["action"]["type"] for x in events if x["event"]=="action"}
        self.assertTrue({"click","type","hotkey","double_click","drag","scroll","wait"} <= actions)
        self.assertTrue(any(x["event"]=="finish" for x in events))

    def test_frozen_test_never_calls_optimizer_or_claims_official_scores(self):
        frozen=verify_frozen(ROOT/"artifacts/frozen-final")
        self.assertEqual(frozen["best_candidate"],2)
        result=load(ROOT/"artifacts/frozen-final-test/test-result.json")
        self.assertTrue(result["eligible"])
        self.assertFalse(result["official_benchmark_result"])
        self.assertTrue(result["simulated"])
        ledger=(ROOT/"artifacts/frozen-final-test/test-ledger.jsonl").read_text()
        events=[json.loads(x) for x in ledger.splitlines()]
        self.assertFalse(any(x.get("role")=="optimizer" for x in events))
        self.assertNotIn("practice-test-1",(ROOT/"artifacts/offline-final/ledger.jsonl").read_text())

    def test_frozen_source_tampering_is_rejected(self):
        parent=ROOT/".test-tmp"
        parent.mkdir(exist_ok=True)
        temp=tempfile.TemporaryDirectory(dir=parent)
        target=Path(temp.name)/"frozen"
        try:
            shutil.copytree(ROOT/"artifacts/frozen-final",target)
            with (target/"graph.py").open("a") as handle:
                handle.write("\n# tampered\n")
            with self.assertRaisesRegex(ValueError,"Frozen artifact modified"):
                verify_frozen(target)
        finally:
            if not Path(temp.name).resolve().is_relative_to(ROOT.resolve()):
                raise ValueError("Refusing cleanup outside project")
            temp.cleanup()
