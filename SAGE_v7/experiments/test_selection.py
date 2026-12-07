from dataclasses import replace
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
from replay_selection import replay
from sage7.core import Graph
from sage7.evolution import Trial, assess


class TestEdgeSelection(unittest.TestCase):
    parent = Graph(recover=("monitor", "planner", "solver"))
    child = replace(parent, recover=("monitor", "solver"))

    def row(self, graph, task_id, route, tokens, *, score=1, status="verified"):
        return Trial(task_id, "validation", graph.identity, task_id + "-paired", score, tokens,
                     tuple((event, getattr(graph, event)) for event in route), {}, episode_status=status)

    def test_archived_critic_errors_do_not_earn_token_credit(self):
        archive = Path(__file__).resolve().parents[2] / "projects/sage-evolution-diagnostic-20261125/evidence.json"
        output = replay(archive)
        before, after = output["historical_approved"], output["replayed_review"]
        self.assertTrue(before)
        self.assertFalse(after["approved"])
        self.assertEqual(after["scores"], [1, 1])
        self.assertEqual(after["tokens"], [116235, 85051])
        self.assertEqual(after["supported_net_token_saving"], 0)
        self.assertEqual(len(after["changed_tasks"]), 1)

    def test_sequence_length_is_not_activation(self):
        old = self.row(self.parent, "v", ["begin", "advance", "advance"], 100)
        new = self.row(self.child, "v", ["begin", "advance"], 80)
        self.assertEqual(assess(self.parent, self.child, [], [old], [new])["reason"],
                         "changed_route_not_observed")

    def test_different_task_cannot_supply_quality_gain_for_unused_route(self):
        old = [self.row(self.parent, "used", ["recover"], 100), self.row(self.parent, "unused", ["begin"], 100, score=0)]
        new = [self.row(self.child, "used", ["recover"], 100), self.row(self.child, "unused", ["begin"], 100)]
        self.assertFalse(assess(self.parent, self.child, [], old, new)["approved"])
        new[1] = self.row(self.child, "unused", ["begin", "recover"], 100)
        self.assertEqual(assess(self.parent, self.child, [], old, new)["reason"], "official_quality_gain")

    def test_incomparable_pairs_cannot_hide_cost_increases(self):
        old = [self.row(self.parent, "clean", ["recover"], 80), self.row(self.parent, "error", ["recover"], 100)]
        new = [self.row(self.child, "clean", ["recover"], 90), self.row(self.child, "error", ["recover"], 30, status="protocol_error")]
        result = assess(self.parent, self.child, [], old, new)
        self.assertFalse(result["approved"])
        self.assertEqual(result["supported_net_token_saving"], -10)
        new[0] = self.row(self.child, "clean", ["recover"], 40)
        new[1] = self.row(self.child, "error", ["recover"], 150, status="protocol_error")
        result = assess(self.parent, self.child, [], old, new)
        self.assertEqual(result["supported_net_token_saving"], -10)
        self.assertFalse(result["approved"])
        new[1] = self.row(self.child, "error", ["recover"], 105, status="protocol_error")
        result = assess(self.parent, self.child, [], old, new)
        self.assertEqual(result["supported_net_token_saving"], 35)
        self.assertEqual(result["reason"], "comparable_token_saving")

    def test_bad_source_receipts_rejected(self):
        run = dict(task_id="t", run_id="r", status="verified", project_tokens=80)
        grade = dict(task_id="t", run_id="r", score=1, status="graded", cleaned=True)
        for mismatch in ({"status": "cleanup_error"}, {"cleaned": False}, {"episode_status": "protocol_error"},
                         {"project_tokens": 70}, {"wz7_cleanup_verified": False}):
            with self.subTest(mismatch=mismatch), self.assertRaises(ValueError):
                Trial.from_records(run, {**grade, **mismatch})


if __name__ == "__main__":
    unittest.main()
