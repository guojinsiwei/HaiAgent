import json
import unittest

from roll_compare import ARMS, summarize


def block(task="t1", point="p1", win=True):
    return [dict(task=task, point=point, repeat=i, arm=a, route="A",
                 diagnostic=(a == "high" and win), score=int(a == "rb" and win))
            for i in range(5) for a in ARMS]


class CompareTests(unittest.TestCase):
    def test_missing_direction_and_common_support(self):
        rows = block()
        for r in rows:
            if r["arm"] == "high":
                r["route"] = ["A", "B", "B", "A", None][r["repeat"]]
            if r["arm"] == "delta" and r["repeat"] > 0:
                r["route"] = None
        out = summarize(rows)
        h = out["arms"]["high"]
        self.assertEqual(h["route_missing"]["estimate"], .2)
        self.assertEqual(h["within_missing"]["estimate"], .4)
        self.assertEqual(h["within"]["estimate"], 2 / 3)
        pair = out["pairs"]["high-rb"]
        self.assertEqual(pair["across_missing"]["estimate"], .2)
        self.assertEqual(pair["across"]["estimate"], .5)
        self.assertAlmostEqual(pair["excess"]["estimate"], 1 / 6)
        pair = out["pairs"]["high-delta"]
        self.assertEqual(pair["across"]["estimate"], .5)
        self.assertIsNone(pair["across_common"]["estimate"])
        self.assertEqual(pair["excess"]["points"], 0)
        self.assertIsNone(pair["excess"]["ci95"])
        self.assertEqual(pair["score_diff"]["points"], 1)

    def test_cross_pairs_and_matched_repeats_are_different(self):
        rows = block()
        for r in rows:
            r["route"] = str(r["repeat"])
        pair = summarize(rows)["pairs"]["rb-delta"]
        self.assertEqual(pair["matched"]["estimate"], 0)
        self.assertEqual(pair["across"]["estimate"], .8)
        self.assertEqual(pair["within_mean_common"]["estimate"], 1)
        self.assertAlmostEqual(pair["excess"]["estimate"], -.2)

    def test_equal_task_weight_and_paired_bootstrap(self):
        rows = block() + block("t1", "p2") + block("t2", "p3", False)
        out = summarize(rows, samples=500)
        self.assertEqual((out["points"], out["tasks"]), (3, 2))
        self.assertEqual(out["arms"]["high"]["diagnostic"]["estimate"], .5)
        pair = out["pairs"]["high-rb"]
        self.assertEqual(pair["score_diff"]["estimate"], -.5)
        self.assertEqual(pair["score_diff"]["ci95"], [-1, 0])
        self.assertEqual(pair["diagnostic_diff"]["estimate"], .5)
        self.assertEqual(pair["diagnostic_diff"]["ci95"], [0, 1])
        self.assertEqual(out, summarize(rows[::-1], samples=500))
        json.dumps(out, allow_nan=False)

    def test_incomplete_points_and_duplicates(self):
        out = summarize(block() + block("t2", "p2")[:-1])
        self.assertEqual(out["points"], 1)
        self.assertEqual(out["excluded"][0]["complete_repeats"], 4)
        self.assertIsNone(out["arms"]["rb"]["score"]["ci95"])
        self.assertEqual(summarize([])["points"], 0)
        with self.assertRaises(ValueError):
            summarize(block() + block()[:1])
        for k, value in (("diagnostic", 0), ("arm", "bad"), ("score", 2), ("route", "")):
            rows = block()
            rows[0][k] = value
            with self.assertRaises(ValueError):
                summarize(rows)

    def test_all_directions_missing_keeps_binary_outcomes(self):
        rows = block()
        for r in rows:
            r["route"] = None
        out = summarize(rows)
        self.assertEqual(out["arms"]["rb"]["score"]["estimate"], 1)
        pair = out["pairs"]["high-rb"]
        self.assertIsNone(pair["across"]["estimate"])
        self.assertEqual(pair["across_missing"]["estimate"], 1)
        self.assertIsNone(pair["excess"]["estimate"])
        json.dumps(out, allow_nan=False)


if __name__ == "__main__":
    unittest.main()
