"""Offline contracts for mechanism switches and executable workflow versions."""

from copy import deepcopy
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from additive.config import ARMS, DEFAULT_LIMITS, make_config, validate_config
from additive.graph import initial_graph, iter_roles, validate_graph


class ConfigTests(unittest.TestCase):
    def test_six_arm_matrix_and_shared_start(self):
        expected = {
            "baseline": (False, False, False, False),
            "exploration": (True, False, False, False),
            "local_memory": (False, True, False, False),
            "exploration_local": (True, True, False, False),
            "task_memory": (True, True, True, False),
            "full": (True, True, True, True),
        }
        self.assertEqual(set(ARMS), set(expected))
        for arm, flags in expected.items():
            with self.subTest(arm=arm):
                config = make_config(arm)
                self.assertEqual(tuple(config["features"].values()), flags)
                self.assertEqual(config["graph"], initial_graph())
                self.assertEqual(config["limits"], DEFAULT_LIMITS)
                self.assertEqual(config["reasoning_effort"], "low")
                self.assertFalse(config["allow_live"])
                self.assertEqual(config["validation_tasks"], [])

    def test_config_isolation(self):
        config = make_config("full")
        accepted = validate_config(config)
        config["graph"]["nodes"][0]["when"] = "stalled"
        config["features"]["local_memory"] = False
        config["limits"]["max_steps"] = 1
        self.assertEqual(accepted, make_config("full"))

    def test_rejects_legacy_fields_and_inexact_switches(self):
        cases = []
        config = make_config("baseline")
        config["task_memory_enabled"] = False
        cases.append(config)
        config = make_config("baseline")
        config["features"]["local_memory"] = "false"
        cases.append(config)
        config = make_config("baseline")
        config["features"]["task_memory"] = True
        cases.append(config)
        config = make_config("baseline")
        config["features"]["hidden_memory"] = True
        cases.append(config)
        config = make_config("baseline")
        config["allow_live"] = 1
        cases.append(config)
        for case in cases:
            with self.subTest(config=case):
                with self.assertRaises(ValueError):
                    validate_config(case)

    def test_frozen_arms_cannot_inherit_learned_graph(self):
        for arm in set(ARMS) - {"full"}:
            config = make_config(arm)
            config["graph"]["nodes"][2]["when"] = "stalled"
            with self.subTest(arm=arm), self.assertRaises(ValueError):
                validate_config(config)
        full = make_config("full")
        full["graph"]["nodes"][2]["when"] = "stalled"
        self.assertEqual(validate_config(full)["graph"], full["graph"])

    def test_limits_and_reasoning_are_strict(self):
        for key, value in (("max_steps", True), ("max_requests", 0),
                           ("max_seconds", 86401), ("max_steps", 2.5)):
            config = make_config("baseline")
            config["limits"][key] = value
            with self.subTest(key=key, value=value), self.assertRaises(ValueError):
                validate_config(config)
        config = make_config("baseline")
        config["reasoning_effort"] = "high"
        with self.assertRaises(ValueError):
            validate_config(config)

    def test_validation_tasks_are_explicit_disjoint_ids(self):
        config = make_config("full")
        config["validation_tasks"] = [
            {"task_id": "dev-1", "split": "development"},
            {"task_id": "heldout-1", "split": "validation"},
        ]
        self.assertEqual(validate_config(config), config)
        config["validation_tasks"][1]["task_id"] = "dev-1"
        with self.assertRaises(ValueError):
            validate_config(config)
        config["validation_tasks"] = [{"task_id": "t1", "split": "train"}]
        with self.assertRaises(ValueError):
            validate_config(config)


class GraphTests(unittest.TestCase):
    def roles(self, arm, state=None, graph=None):
        config = make_config(arm)
        return [node["role"] for node in iter_roles(
            graph or config["graph"], config["features"], state or {})]

    def test_baseline_always_calls_only_solver(self):
        for state in ({}, {"has_transition": True, "needs_plan": True, "stalled": True}):
            self.assertEqual(self.roles("baseline", state), ["solver"])

    def test_disabled_features_skip_all_related_roles(self):
        state = {"has_transition": True, "needs_plan": True}
        self.assertEqual(self.roles("exploration", state),
                         ["converter", "monitor", "planner", "solver"])
        self.assertEqual(self.roles("local_memory", state), ["remember", "solver"])
        self.assertEqual(self.roles("exploration_local", state),
                         ["converter", "monitor", "planner", "remember", "solver"])

    def test_conditions_read_runtime_updates_between_calls(self):
        config = make_config("full")
        config["graph"]["nodes"][2]["when"] = "stalled"
        state = {"has_transition": True, "stalled": False}
        calls = iter_roles(config["graph"], config["features"], state)
        self.assertEqual(next(calls)["role"], "converter")
        self.assertEqual(next(calls)["role"], "monitor")
        state["stalled"] = True
        self.assertEqual(next(calls)["role"], "planner")
        self.assertEqual([node["role"] for node in calls], ["remember", "solver"])

    def test_changed_graph_changes_execution_order_and_extra_call(self):
        graph = initial_graph()
        graph["entry"] = "remember"
        by_id = {node["id"]: node for node in graph["nodes"]}
        by_id["remember"]["next"] = "convert"
        by_id["plan"]["next"] = "check-again"
        graph["nodes"].append({"id": "check-again", "role": "monitor", "when": "stalled", "next": "solve"})
        state = {"has_transition": True, "needs_plan": True, "stalled": True}
        self.assertEqual(self.roles("full", state, graph),
                         ["remember", "converter", "monitor", "planner", "monitor", "solver"])
        self.assertEqual(self.roles("baseline", state, graph), ["solver"])

    def test_inflight_graph_switches_and_yielded_nodes_are_snapshots(self):
        config = make_config("full")
        state = {"has_transition": True, "needs_plan": True}
        calls = iter_roles(config["graph"], config["features"], state)
        first = next(calls)
        first["next"] = "solve"
        config["graph"]["nodes"][1]["when"] = "stalled"
        config["features"]["exploration"] = False
        self.assertEqual([node["role"] for node in calls],
                         ["monitor", "planner", "remember", "solver"])

    def test_rejects_cycles_unknown_edges_or_hidden_configuration(self):
        cases = []
        graph = initial_graph()
        graph["nodes"][1]["next"] = "convert"
        cases.append(graph)
        graph = initial_graph()
        graph["nodes"][1]["next"] = "missing"
        cases.append(graph)
        graph = initial_graph()
        graph["nodes"][1]["feature"] = "task_memory"
        cases.append(graph)
        graph = initial_graph()
        graph["nodes"][1]["when"] = "eval(something)"
        cases.append(graph)
        graph = initial_graph()
        graph["nodes"][1]["role"] = "open_cua"
        cases.append(graph)
        graph = initial_graph()
        graph["entry"] = "solve"
        cases.append(graph)
        for graph in cases:
            with self.subTest(graph=graph), self.assertRaises(ValueError):
                validate_graph(graph)

    def test_rejects_missing_multiple_conditional_or_nonterminal_solver(self):
        for alteration in ("missing", "multiple", "conditional", "nonterminal"):
            graph = initial_graph()
            if alteration == "missing":
                graph["nodes"][-1]["role"] = "monitor"
            elif alteration == "multiple":
                graph["nodes"][0]["role"] = "solver"
            elif alteration == "conditional":
                graph["nodes"][-1]["when"] = "stalled"
            else:
                graph["nodes"][-1]["next"] = "convert"
            with self.subTest(alteration=alteration), self.assertRaises(ValueError):
                validate_graph(graph)

    def test_absolute_visit_bound(self):
        for maximum in (True, 0, 4, 33):
            graph = initial_graph()
            graph["max_visits"] = maximum
            with self.subTest(maximum=maximum), self.assertRaises(ValueError):
                validate_graph(graph)

    def test_predicates_require_boolean_state(self):
        with self.assertRaises(ValueError):
            self.roles("full", {"has_transition": "false"})


if __name__ == "__main__":
    unittest.main()
