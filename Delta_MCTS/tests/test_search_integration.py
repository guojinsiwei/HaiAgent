"""End-to-end route selection in real forked workspaces, with no API calls."""

import json
import sys
import tempfile
import unittest
from dataclasses import replace
from pathlib import Path

from evidence_mcts.agent import TaskRunner
from evidence_mcts.environment import ForkedWorkspaceEnvironment
from evidence_mcts.mcts import CoverageGuidedMCTS, MCTSConfig
from evidence_mcts.models import (
    CommandResult,
    CommandSpec,
    EnvironmentSnapshot,
    ExecutionOutcome,
    MacroAction,
    SearchGraph,
    StructuredContext,
    TaskSpec,
    TransitionAssessment,
    TransitionUpdate,
)
from evidence_mcts.rules import TaskRuleStore


KEY = "upper_has_larger_error"
MEASURE = """\
import json
import sys
from pathlib import Path

upper, lower = json.loads(Path("errors.json").read_text())
value = sum(upper) > sum(lower)
if sys.argv[1] == "reversed":
    value = not value
print("measured both halves")
if sys.argv[1] != "plain":
    print("MCTS_OBSERVATION " + json.dumps({"key": "upper_has_larger_error", "value": value}))
"""
CHECK = """\
import json
from pathlib import Path

rows = json.loads(Path("errors.json").read_text())
expected = max(zip(("upper", "lower"), rows), key=lambda part: sum(part[1]))[0]
assert Path("answer.txt").read_text() == expected
"""


def python_command(*args):
    return CommandSpec((sys.executable, "-B", *args), "run fixture command")


class OrderedPolicy:
    """Always propose upper before lower, independently of workspace and observations."""

    def __init__(self, measurement, conditions, extra_steps=0):
        self.measurement = measurement
        self.conditions = conditions
        self.extra_steps = extra_steps

    def propose_initial_skeleton(self, **kwargs):
        probes = ("actual", "reversed") if self.measurement == "disputed" else (self.measurement,)
        return (MacroAction.create(
            name="measure", rationale="Locate the larger error", intent="explore",
            semantic_direction_id="measure", semantic_direction_label="Measure both halves",
            commands=tuple(python_command("measure.py", mode) for mode in probes), observation_keys=(KEY,),
        ),)

    def propose_actions(self, *, limit, **kwargs):
        candidates = []
        for half, expected_value in zip(("upper", "lower"), self.conditions):
            write_answer = python_command(
                "-c", f"from pathlib import Path; Path('answer.txt').write_text('{half}')"
            )
            prechecks = ()
            if half == "upper":
                prechecks = (python_command("-c", "print('precheck')"),) * self.extra_steps
            candidates.append(MacroAction.create(
                name=half, rationale=f"Test the {half} half", intent="candidate",
                semantic_direction_id=half, semantic_direction_label=f"Choose {half}",
                commands=(*prechecks, write_answer), verification_commands=(python_command("check.py"),),
                evidence_conditions=((KEY, expected_value),),
            ))
        return tuple(candidates[:limit])

    def update_transition(self, *, action, task, previous, outcome):
        passed = outcome.functional_validation_succeeded
        assessment = TransitionAssessment(
            "covered" if passed else "exploring", passed, "Checked the public task",
            task.required_success_criteria if passed else (),
        )
        return TransitionUpdate(assessment, previous)


class SearchIntegrationTests(unittest.TestCase):
    def run_search(self, *, enabled=True, measurement="actual", conditions=(True, False),
                   upper_larger=False, extra_steps=0, tool_budget=16):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        root = Path(temporary.name)
        seed = root / "seed"
        seed.mkdir()
        rows = ([8, 4], [1, 2]) if upper_larger else ([1, 2], [8, 4])
        (seed / "errors.json").write_text(json.dumps(rows), encoding="utf-8")
        (seed / "measure.py").write_text(MEASURE, encoding="utf-8")
        (seed / "check.py").write_text(CHECK, encoding="utf-8")
        environment = ForkedWorkspaceEnvironment(seed, root / "runs")
        policy = OrderedPolicy(measurement, conditions, extra_steps)
        config = MCTSConfig(
            max_iterations=2, max_total_tool_calls=tool_budget, use_route_evidence=enabled,
        )
        task = TaskSpec.create("Identify the half with greater total error.", ("answer.txt names that half.",))
        result = TaskRunner(environment, policy, config).run(task)
        self.assertFalse((seed / "answer.txt").exists())
        return result

    def actions(self, result):
        return [step.action.name for step in result.transitions]

    def test_same_snapshot_observation_changes_route_and_passes_independent_check(self):
        historical = self.run_search(enabled=False)
        current = self.run_search()
        for result in (historical, current):
            probe = result.transitions[0].outcome
            self.assertFalse(probe.workspace_changed)
            self.assertIn('"value": false', probe.command_results[0].stdout)
            self.assertEqual(result.interaction_rounds, 2)
        self.assertEqual(self.actions(historical), ["measure", "upper"])
        self.assertFalse(historical.verified_success)
        self.assertFalse(historical.transitions[-1].outcome.functional_validation_succeeded)
        self.assertEqual(self.actions(current), ["measure", "lower"])
        self.assertTrue(current.verified_success)
        self.assertTrue(current.transitions[-1].outcome.functional_validation_succeeded)
        self.assertEqual(current.final_verification_tool_calls, 1)
        self.assertEqual((Path(current.best_node.snapshot.location) / "answer.txt").read_text(), "lower")

    def test_observation_in_opposite_direction_preserves_supported_first_route(self):
        result = self.run_search(upper_larger=True)
        self.assertEqual(self.actions(result), ["measure", "upper"])
        self.assertTrue(result.verified_success)

    def test_missing_and_conflicting_observations_preserve_original_order(self):
        for mode in ("plain", "disputed"):
            with self.subTest(mode=mode):
                original = self.run_search(enabled=False, measurement=mode)
                result = self.run_search(measurement=mode)
                self.assertEqual(self.actions(original), ["measure", "upper"])
                self.assertEqual(self.actions(result), self.actions(original))
                self.assertEqual(result.total_tool_calls, original.total_tool_calls)
                self.assertEqual(result.verified_success, original.verified_success)

    def test_all_candidates_contradicted_still_executes_and_can_pass(self):
        result = self.run_search(upper_larger=True, conditions=(False, False))
        self.assertEqual(self.actions(result), ["measure", "upper"])
        self.assertTrue(result.verified_success)
        self.assertEqual(result.final_verification_tool_calls, 1)

    def test_expensive_supported_candidate_leaves_room_for_affordable_alternative(self):
        # With four calls, a probe plus the lower candidate leaves one for final rechecking.
        result = self.run_search(conditions=(False, True), extra_steps=2, tool_budget=4)
        self.assertEqual(self.actions(result), ["measure", "lower"])
        self.assertTrue(result.verified_success)
        self.assertEqual(result.final_verification_tool_calls, 1)
        self.assertLessEqual(result.total_tool_calls, 4)

    def test_new_evidence_reorders_existing_edges_and_releases_working_branch(self):
        task = TaskSpec.create("Choose a half")
        policy = OrderedPolicy("actual", (True, False))
        search = CoverageGuidedMCTS(
            environment=None, policy=policy, rule_store=TaskRuleStore(task.task_id),
            mcts_config=MCTSConfig(base_children_per_node=2, max_children_per_node=2),
        )
        search._solve_mode = True
        graph = SearchGraph()
        context = StructuredContext(task_goal=task.goal)

        def snapshot(name):
            return EnvironmentSnapshot(name, name, name, name)

        def add_child(parent, action, name):
            node, edge, _ = graph.add_or_merge_child(
                parent=parent, context=context, snapshot=snapshot(name), action=action,
                terminal=False, semantic_coverage_rate=0, applicable_rule_ids=(),
            )
            return node, edge

        root = graph.add_root(context, snapshot("root"))
        upper_action, lower_action = policy.propose_actions(limit=2)
        upper, upper_edge = add_child(root, upper_action, "upper workspace")
        lower, lower_edge = add_child(root, lower_action, "lower workspace")
        probe, = policy.propose_initial_skeleton()
        detail, detail_edge = add_child(upper, probe, "upper detail")
        for node in (lower, detail):
            node.pending_actions.append(probe)
        root.visits = 4
        upper_edge.visits = lower_edge.visits = 2
        upper_edge.total_value, lower_edge.total_value = 1.2, 1.0
        search._working_node_id = detail.node_id
        search._working_path_edge_ids = (upper_edge.edge_id, detail_edge.edge_id)

        def observe_at_root(source_name, value):
            cmd = python_command(source_name)
            text = "MCTS_OBSERVATION " + json.dumps({"key": KEY, "value": value})
            receipt = CommandResult(cmd, 0, text, "", 0)
            source_probe = replace(probe, commands=(cmd,))
            search.route_evidence.observe(ExecutionOutcome(root.snapshot, root.snapshot, source_probe, (receipt,)))

        observe_at_root("initial-reader.py", True)
        node, path = search._select(graph, task, iteration=5)
        self.assertIs(node, detail)
        self.assertEqual(path, [upper_edge, detail_edge])
        self.assertGreater(search._selection_score(root, upper_edge), search._selection_score(root, lower_edge))

        observe_at_root("independent-reader.py", False)
        observe_at_root("second-independent-reader.py", False)
        node, path = search._select(graph, task, iteration=6)
        self.assertIs(node, lower)
        self.assertEqual(path, [lower_edge])
        self.assertGreater(search._selection_score(root, lower_edge), search._selection_score(root, upper_edge))
        self.assertEqual((upper_edge.visits, upper_edge.total_value), (2, 1.2))
        self.assertEqual((lower_edge.visits, lower_edge.total_value), (2, 1.0))
        self.assertFalse(upper.exhausted)


if __name__ == "__main__":
    unittest.main()
