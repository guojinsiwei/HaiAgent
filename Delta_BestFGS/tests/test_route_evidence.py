import json
import unittest
from dataclasses import replace
from itertools import count

from evidence_bestfgs.models import CommandResult, CommandSpec, EnvironmentSnapshot, ExecutionOutcome, MacroAction
from evidence_bestfgs.route_evidence import RouteEvidence, normalize_conditions, normalize_observation_keys


def observation(key, value):
    return "MCTS_OBSERVATION " + json.dumps({"key": key, "value": value})


def command(name="read", **kwargs):
    return CommandSpec((name,), kwargs.pop("description", name), **kwargs)


class RouteEvidenceTest(unittest.TestCase):
    def setUp(self):
        self.ledger = RouteEvidence()
        self.clock = count(1)

    def outcome(self, output, *, cmd=None, keys=("mode",), fp="A"):
        cmd = cmd or command()
        snapshot = EnvironmentSnapshot("file-tree", ".", fp, "")
        action = MacroAction("probe", "probe", "", "r", "r", (cmd,), observation_keys=keys)
        result = CommandResult(cmd, 0, output, "", 0.01)
        return ExecutionOutcome(snapshot, snapshot, action, (result,), started_at=next(self.clock))

    def sample(self, src, value, **kwargs):
        return self.ledger.observe(self.outcome(observation("mode", value), cmd=command(src, **kwargs)))

    def test_dedup_and_command_identity(self):
        orig = self.outcome(observation("mode", False))
        self.assertEqual(self.ledger.observe(orig), ["E1"])
        self.assertEqual(self.ledger.observe(orig), [])
        self.assertEqual(self.sample("read", False, description="same measurement, new label"), [])
        self.assertEqual(self.sample("read", True, timeout_seconds=3), ["E2"])
        self.assertEqual(self.ledger.rank("A", (("mode", True),)), 1)
        self.assertEqual(self.ledger.observe(orig), [])  # replaying a superseded record
        self.assertFalse(self.ledger.recall("E1")["value"])
        self.assertEqual(self.ledger.recall("E1")["line"], observation("mode", False))
        self.assertTrue(self.ledger.recall("E2")["value"])
        self.assertEqual(self.sample("read", False), ["E3"])  # genuine later remeasurement
        self.assertEqual(self.ledger.panel("A")["observations"][0]["sources"], 1)
        self.assertIsNone(self.ledger.recall("E404"))

    def test_competing_observations_and_recheck(self):
        self.sample("sample-a", "bottom")
        self.sample("sample-b", "top")
        self.assertEqual(self.ledger.rank("A", (("mode", "bottom"),)), 0)
        self.assertTrue(self.ledger.needs_recheck("A", ("mode",)))
        self.assertFalse(self.ledger.needs_recheck("B", ("mode",)))
        self.assertEqual(self.ledger.panel("A")["observations"][0]["status"], "contested")
        self.sample("sample-c", "bottom")
        self.sample("sample-d", "unknown-quadrant")
        self.assertEqual(self.ledger.rank("A", (("mode", "bottom"),)), 1)  # unique plurality, 2:1:1
        self.assertFalse(self.ledger.needs_recheck("A", ("mode",)))
        self.assertEqual(self.ledger.rank("B", (("mode", "bottom"),)), 0)
        self.sample("sample-d", "top")
        self.assertEqual(self.ledger.rank("A", (("mode", "bottom"),)), 0)
        self.sample("sample-c", "top")
        self.assertEqual(self.ledger.rank("A", (("mode", "bottom"),)), -1)

    def test_measurement_origin_gates(self):
        orig = self.outcome(observation("mode", "x"))
        result = orig.command_results[0]
        failed = replace(result, return_code=23)
        ignored = [
            replace(orig, action=replace(orig.action, observation_keys=())),
            replace(orig, action=replace(orig.action, observation_keys=("score",))),
            replace(orig, action=replace(orig.action, intent="verify")),
            replace(orig, resulting_snapshot=replace(orig.resulting_snapshot, fingerprint="B")),
            replace(orig, command_results=(failed,)),
            replace(orig, command_results=(result, failed)),
            replace(orig, validation_results=(failed,)),
            replace(orig, command_results=(replace(result, stdout="", stderr=result.stdout),)),
            replace(orig, command_results=(replace(result, stdout=""),), validation_results=(result,)),
            replace(orig, command_results=(replace(result, stdout=""),), functional_validation_results=(result,)),
        ]
        for attempt in ignored:
            self.assertEqual(self.ledger.observe(attempt), [])
        self.assertEqual(self.ledger.observe(orig), ["E1"])

    def test_only_an_unseen_source_gets_recheck_priority(self):
        self.sample("reader", "up")
        self.sample("alternate", "down")
        action = self.outcome("", cmd=command("third")).action
        self.assertTrue(self.ledger.can_recheck("A", action))
        self.assertFalse(self.ledger.can_recheck("B", action))
        self.assertFalse(self.ledger.can_recheck("A", replace(action, observation_keys=("other",))))
        self.assertFalse(self.ledger.can_recheck("A", replace(action, intent="exploit")))
        labels_only = (command("reader", description="another name"),)
        self.assertFalse(self.ledger.can_recheck("A", replace(action, commands=labels_only)))
        self.sample("third", "down")
        self.assertFalse(self.ledger.can_recheck("A", self.outcome("", cmd=command("fourth")).action))

    def test_parser_and_condition_types(self):
        valid = observation("mode", 1)
        output = "\n".join([" " + valid, valid.replace("1", "Infinity"), valid.replace("1", "NaN"),
                            valid.replace("1", "null"), valid.replace("1", "1e999"),
                            valid.replace('"mode"', '"a","key":"mode"'), valid + " trailing",
                            "quoted " + valid, observation("undeclared", 0), valid + "\r", valid])
        self.assertEqual(self.ledger.observe(self.outcome(output)), ["E1"])
        self.assertEqual(self.ledger.rank("A", (("mode", True),)), -1)
        self.assertEqual(self.ledger.rank("A", (("mode", 1.0),)), 1)
        self.assertEqual(self.ledger.rank("A", (("mode", "1"),)), -1)
        self.assertEqual(self.ledger.rank("A", (("missing", 1), ("mode", 2))), -1)
        self.assertEqual(self.ledger.rank("A", (("missing", 1), ("mode", 1))), 0)
        self.assertEqual(self.ledger.rank("A", ()), 0)
        self.sample("second", True)
        self.assertTrue(self.ledger.needs_recheck("A", ("mode",)))
        self.assertEqual(normalize_conditions({"b": True, "a": 1.0}), (("a", 1.0), ("b", True)))
        for bad in ([[1, 2]], {"name": None}, {"name": 2, "other": float("inf")}, {"": 1}):
            self.assertEqual(normalize_conditions(bad), ())
        self.assertEqual(normalize_observation_keys(["b", "a", "b"]), ("b", "a"))
        for bad in ("abc", [""], [3], {"key": True}):
            self.assertEqual(normalize_observation_keys(bad), ())

    def test_panel_window_does_not_limit_rank_or_recall(self):
        keys = tuple("k" + str(n) for n in range(30))
        value = "a" * 1500
        all_obs = "\n".join(observation(k, value) for k in keys)
        self.ledger.observe(self.outcome(all_obs, keys=keys))
        panel = self.ledger.panel("A")
        self.assertEqual(panel["observations"][0]["key"], "k29")
        self.assertEqual(len(panel["observations"]) + panel["omitted"], len(keys))
        self.assertGreater(panel["omitted"], 0)
        self.assertLess(len(json.dumps(panel)), 4200)
        self.assertEqual(self.ledger.rank("A", (("k0", value),)), 1)
        self.assertEqual(self.ledger.recall("E1")["value"], value)

    def test_stdin_and_cwd_distinguish_measurement_sources(self):
        self.sample("read", "a")
        self.sample("read", "b", stdin="second input")
        self.sample("read", "b", cwd="fixtures")
        self.assertEqual(self.ledger.rank("A", (("mode", "b"),)), 1)
        summary = self.ledger.panel("A")["observations"][0]
        self.assertEqual(summary["sources"], 3)
        self.assertEqual(set(summary["evidence_ids"]), {"E1", "E2", "E3"})


if __name__ == "__main__":
    unittest.main()
