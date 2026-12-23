from copy import deepcopy
import json
import unittest

if __package__:
    from .learn import choose, fit, replay
else:
    from learn import choose, fit, replay


STATE = dict(memory="applicable", rival="deferred", progress="blocked")
DEFAULT = dict(action="continue", preference={})


def pair(i, scores=(1, 1), tokens=(100, 80), *, action="contrast", group=None,
         domain="swegym", features=None, **preference):
    return dict(task=f"case-{i}", group=group or f"repo-{i}", domain=domain,
                anchor=f"{i:064x}", split="train", features=dict(features or STATE),
                control=dict(action="continue", score=scores[0], tokens=tokens[0], executed=True),
                candidate=dict(action=action, score=scores[1], tokens=tokens[1],
                               executed=True, **preference))


class LearnerTest(unittest.TestCase):
    def test_joint_preference_and_domains(self):
        pref = dict(axis="mechanism", memory="apply", route="reconsider")
        rows = [pair(i, **pref) for i in range(3)]
        rows.extend(pair(i, action="deepen", domain="appworld") for i in range(3))
        before = deepcopy(rows)
        result = json.loads(json.dumps(fit(rows), allow_nan=False))
        self.assertEqual(rows, before)
        self.assertEqual(fit(reversed(rows)), result)
        self.assertEqual(choose(result, "swegym", STATE), dict(action="contrast", preference=pref))
        self.assertEqual(choose(result, "appworld", STATE), dict(action="deepen", preference={}))
        for state in [None, {}, dict(STATE, rival="ready"), dict(STATE, memory="none"),
                      dict(STATE, progress="advancing")]:
            self.assertEqual(choose(result, "swegym", state), DEFAULT)

    def test_unknown_features_cannot_reach_runtime_policy(self):
        examples = [pair(i, features=dict(STATE, label="private", task=f"hidden-{i}"))
                    for i in range(3)]
        policy = fit(examples)
        self.assertEqual(policy["rules"][0]["when"], STATE)
        self.assertNotIn("private", json.dumps(policy))
        self.assertNotIn("hidden", json.dumps(policy))

    def test_success_over_cost_and_regression_revoke(self):
        rows = [pair(i, (0, 1), (20, 150)) for i in range(3)]
        self.assertEqual(choose(fit(rows), "swegym", STATE), dict(action="contrast", preference={}))
        rows.append(pair(3, (1, 0), (10000, 1)))
        self.assertEqual(fit(rows)["rules"], [])

    def test_one_winning_repo_cannot_carry_rule(self):
        rows = [pair(i, (0, 1), group="same") for i in range(5)]
        self.assertFalse(fit(rows)["rules"])
        rows += [pair(5), pair(6)]
        self.assertFalse(fit(rows)["rules"])

    def test_economy_requires_common_passes_and_group_stability(self):
        self.assertFalse(fit([pair(i, (0, 0)) for i in range(4)])["rules"])
        rows = [pair(i) for i in range(4)] + [pair(4, tokens=(1000, 200)), pair(5, tokens=(1000, 1200))]
        self.assertEqual(fit(rows)["audit"]["candidates"][0]["result"], "unstable_savings")
        self.assertFalse(fit([pair(i) for i in range(4)] + [pair(4, (0, 0), (10, 500))])["rules"])

    def test_no_credit_across_different_preferences(self):
        rows = [pair(i, axis=axis) for i, axis in enumerate(("mechanism", "target", "hypothesis"))]
        self.assertFalse(fit(rows)["rules"])
        for i in range(4, 7):
            rows.extend([pair(i), pair(i, preference={"axis": "mechanism"}, tokens=(100, 60))])
        self.assertEqual(fit(rows)["rules"][0]["preference"], {"axis": "mechanism"})

    def test_competition_requires_direct_support(self):
        rows = [pair(i) for i in range(3)] + [pair(i, action="deepen") for i in range(3, 6)]
        self.assertFalse(fit(rows)["rules"])
        rows += [pair(i, action="deepen", tokens=(100, 50)) for i in range(3)]
        self.assertEqual(choose(fit(rows), "swegym", STATE)["action"], "deepen")

    def test_validation_faults_and_unbound_data_rejected(self):
        for updates in (dict(split="validation"), dict(anchor="bogus"), dict(group=""),
                        dict(features={"progress": "blocked"}), dict(status="error")):
            with self.assertRaises(ValueError):
                fit([dict(pair(1), **updates)])
        for k, v in (("anchor", "f" * 64), ("features", {}), ("tokens", True), ("score", 0.2),
                     ("action", "continue"), ("executed", False), ("model", "different"),
                     ("axis", "invalid"), ("preference", {"task": "post-run"}),
                     ("environment", "other"), ("status", "error"), ("group", "other")):
            row = pair(1)
            row["candidate"][k] = v
            with self.subTest(field=k), self.assertRaises(ValueError):
                fit([row])
        for item in (pair(1, memory="apply", features=dict(STATE, memory="recheck")),
                     pair(1, route="reconsider", features=dict(STATE, rival="none")),
                     pair(1, action="deepen", axis="target")):
            with self.assertRaises(ValueError):
                fit([item])

    def test_duplicate_and_conflicting_arms_rejected(self):
        for row in (pair(1), pair(1, memory="auto"), pair(1, group="different"),
                    pair(1, action="deepen", tokens=(90, 70)),
                    pair(1, action="deepen", features=dict(STATE, progress="advancing"))):
            with self.assertRaises(ValueError):
                fit([pair(1), row])

    def test_group_isolation_and_observed_replay(self):
        rows = [pair(i) for i in range(3)]
        self.assertEqual(fit(rows, exclude="repo-0"), fit(rows[1:]))
        self.assertEqual(replay(rows)["proposed"], 0)
        rows += [pair(3), pair(4, action="deepen")]
        report = replay(rows)
        self.assertEqual((report["tasks"], report["proposed"], report["unsupported"]), (5, 5, 1))
        costs = {r["fixed"]["action"]: r["stats"] for r in report["comparisons"]}
        self.assertEqual(costs["continue"]["pairs"], 4)
        self.assertEqual(costs["continue"]["saved"], 80)
        self.assertEqual(costs["contrast"]["saved"], 0)
        self.assertNotIn("deepen", costs)


if __name__ == "__main__":
    unittest.main()
