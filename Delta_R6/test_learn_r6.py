import json
import unittest
from copy import deepcopy

if __package__:
    from .learn_r6 import fit, predict
else:
    from learn_r6 import fit, predict


def pair(i, scores=(1, 1), cost=(100, 80), *, action="contrast", reverse=False,
         group=None, state="solo", domain="appworld", context=None):
    def arm(name, idx):
        return dict(policy={state: name}, score=scores[idx], tokens=cost[idx])

    a, b = arm("native", 0), arm(action, 1)
    return dict(domain=domain, task=f"task-{i}", split="train", status="matched",
                group=group or f"group-{i}", state=state,
                context={"unknowns": "many"} if context is None else context,
                parent=b if reverse else a, child=a if reverse else b)


class LearnTest(unittest.TestCase):
    def test_native_default_and_exact_context(self):
        self.assertEqual(fit([])["rules"], [])
        rows = [pair(i, action="deepen") for i in range(4)]
        policy = json.loads(json.dumps(fit(rows), allow_nan=False))
        self.assertEqual(policy["rules"], [
            dict(domain="appworld", state="solo", when={"unknowns": "many"}, action="deepen")])
        ctx = {"unknowns": "many", "task": "unseen"}
        self.assertEqual(predict(policy, "appworld", "solo", ctx), "deepen")
        for absent in (None, {}, {"unknowns": "one"}, {"unknowns": "wrong"}):
            self.assertEqual(predict(policy, "appworld", "solo", absent), "native")
        self.assertEqual(predict(policy, "appworld", "rival", ctx), "native")
        self.assertEqual(predict(policy, "swegym", "solo", ctx), "native")

    def test_direction_symmetry_and_order_independence(self):
        rows = [pair(i, (0, 1), (100, 400), reverse=i % 2) for i in range(4)]
        snapshot = deepcopy(rows)
        learned = fit(rows)
        self.assertEqual(rows, snapshot)
        self.assertEqual(learned, fit(rows[::-1]))
        self.assertEqual(learned["audit"]["native_side"], {"parent": 2, "child": 2})
        cand = learned["audit"]["candidates"][0]
        self.assertEqual((cand["criterion"], cand["stats"]["wins"]), ("success", 4))
        self.assertEqual(len(cand["folds"]), 4)
        self.assertTrue(all(f["wins"] == 3 for f in cand["folds"]))
        self.assertEqual(learned["rules"], fit([pair(i, (0, 1)) for i in range(4)])["rules"])

    def test_exclude_non_native_unmatched_or_label_features(self):
        rows = [pair(i) for i in range(4)]
        for r in rows:
            r["parent"]["policy"]["solo"] = "deepen"
        rows.append(dict(split="train", status="failed"))
        rows.extend(pair(i, context={"task": "disallowed", "score": "1", "answer": "yes",
                                    "unknowns": "task-1", "group": "repo"})
                    for i in range(4, 8))
        policy = fit(rows)
        self.assertEqual(policy["rules"], [])
        self.assertEqual(policy["audit"]["skipped"], {
            "no_direct_comparison": 4, "not_matched": 1, "no_allowed_context": 4})
        self.assertNotIn("task-1", json.dumps(policy))

    def test_fail_closed_on_validation_duplicate_and_corrupt_outcomes(self):
        bad = pair(1)
        bad["child"]["tokens"] = 0
        for sample in ([dict(split="validation")], [pair(1), pair(1, reverse=True)],
                       [bad], [dict(pair(2), group="")]):
            with self.assertRaises(ValueError):
                fit(sample)

    def test_repeated_repository_is_not_independent_support(self):
        for domain in ("appworld", "swegym"):
            rows = [pair(i, group=f"repo-{i % 3}", domain=domain) for i in range(30)]
            policy = fit(rows)
            self.assertEqual(policy["rules"], [])
            self.assertEqual(policy["audit"]["candidates"][0]["reason"], "insufficient_groups")

    def test_require_matched_fork_and_reject_inconsistent_metadata(self):
        row = pair(1)
        del row["status"]
        self.assertEqual(fit([row])["audit"]["used"], 0)
        for key, value in (("state", "rival"), ("environment", "other"),
                           ("context", {"unknowns": "one"})):
            row = pair(1)
            row["child"][key] = value
            with self.assertRaisesRegex(ValueError, "inconsistent paired fork"):
                fit([row])

    def test_concentrated_wins_and_regression_revoke_rule(self):
        rows = [pair(i, (0, 1), group="same") for i in range(6)] + [pair(i) for i in range(6, 9)]
        self.assertEqual(fit(rows)["rules"], [])
        rows.append(pair(9, (0, 1)))
        self.assertEqual(len(fit(rows)["rules"]), 1)
        rows.append(pair(10, (1, 0), (100000, 1), reverse=True))
        self.assertEqual(fit(rows)["rules"], [])

    def test_savings_must_survive_removal_of_one_group(self):
        rows = [pair(i, cost=(100, 90)) for i in range(4)]
        rows.extend([pair(4, cost=(1000, 500)), pair(5, cost=(1000, 1100))])
        policy = fit(rows)
        self.assertEqual(policy["rules"], [])
        candidate = policy["audit"]["candidates"][0]
        self.assertEqual(candidate["reason"], "unstable_after_group_removal")
        self.assertEqual([f["held_out"] for f in candidate["folds"] if not f["ok"]], ["group-4"])

    def test_no_savings_reward_for_failed_tasks_or_total_overrun(self):
        failures = [pair(i, (0, 0), (10000, 20)) for i in range(4)]
        self.assertEqual(fit(failures)["rules"], [])
        overrun = [pair(i) for i in range(4)] + [pair(4, (0, 0), (100, 500))]
        self.assertEqual(fit(overrun)["rules"], [])

    def test_accuracy_takes_precedence_and_one_rule_per_slot(self):
        rows = [pair(i, cost=(100, 1)) for i in range(6)]
        rows.extend(pair(i, (0, 1), (10, 100), action="deepen") for i in range(6, 10))
        policy = fit(rows)
        self.assertEqual([r["action"] for r in policy["rules"]], ["deepen"])
        self.assertEqual(sum(c["selected"] for c in policy["audit"]["candidates"]), 1)


if __name__ == "__main__":
    unittest.main()
