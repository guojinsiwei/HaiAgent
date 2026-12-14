"""Exercise evidence-ranked BestFGS against real files and functional checks."""

import json
import sys
import tempfile
import unittest
from dataclasses import replace
from pathlib import Path

from evidence_bestfgs.agent import TaskRunner
from evidence_bestfgs.best_first import SemanticBestFirstGraphSearch
from evidence_bestfgs.environment import ForkedWorkspaceEnvironment
from evidence_bestfgs.models import (
    CommandSpec, MacroAction, SearchGraph, StructuredContext, TaskSpec,
    TransitionAssessment, TransitionUpdate,
)
from evidence_bestfgs.rules import TaskRuleStore
from evidence_bestfgs.search_core import SearchConfig


KEY = "first_row_has_larger_total"
PROBE = """\
import json
import sys
from pathlib import Path

first, second = json.loads(Path("rows.json").read_text())
method = sys.argv[1]
if method == "first_column":
    value = first[0] > second[0]
elif method == "differences":
    value = sum(a - b for a, b in zip(first, second)) > 0
else:
    value = sum(first) > sum(second)
if method == "unstructured":
    print(value)
else:
    print("MCTS_OBSERVATION " + json.dumps({"key": "first_row_has_larger_total", "value": value}))
"""
CHECK = """\
import json
from pathlib import Path

rows = json.loads(Path("rows.json").read_text())
expected = max(zip(("first", "second"), rows), key=lambda pair: sum(pair[1]))[0]
assert Path("answer.txt").read_text() == expected
"""


def python(*args):
    return CommandSpec((sys.executable, "-B", *args), "Run a local fixture operation")


def measurement(name, methods):
    return MacroAction.create(
        name=name, rationale="Measure the relative row totals", intent="explore",
        semantic_direction_id=name, semantic_direction_label=name,
        commands=tuple(python("probe.py", method) for method in methods),
        observation_keys=(KEY,),
    )


def candidate(row, condition):
    return MacroAction.create(
        name=row, rationale="Submit the proposed row", intent="candidate",
        semantic_direction_id=row, semantic_direction_label=row,
        commands=(python("-c", f"from pathlib import Path; Path('answer.txt').write_text('{row}')"),),
        verification_commands=(python("check.py"),), evidence_conditions=((KEY, condition),),
    )


class FixedProposals:
    """Both search configurations receive the same actions in the same order."""

    def __init__(self, methods, conditions, offer_probe):
        self.methods = methods
        self.conditions = conditions
        self.offer_probe = offer_probe
        self.panels = []

    def propose_initial_skeleton(self, **kwargs):
        return (measurement("measure", self.methods),)

    def propose_actions(self, *, limit, budget_status, **kwargs):
        self.panels.append(budget_status.get("route_evidence"))
        offers = [candidate(row, condition) for row, condition in zip(("first", "second"), self.conditions)]
        if self.offer_probe:
            offers.append(measurement("recheck", ("differences",)))
        return tuple(offers[:limit])

    def update_transition(self, *, task, outcome, previous, **kwargs):
        passed = outcome.functional_validation_succeeded
        return TransitionUpdate(
            TransitionAssessment("covered" if passed else "exploring", passed,
                                 "Functional check" if passed else "Pending check",
                                 task.required_success_criteria if passed else ()),
            previous,
        )


class FrontierIntegrationTests(unittest.TestCase):
    def make_environment(self, first_larger=False):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        root = Path(directory.name)
        seed = root / "seed"
        seed.mkdir()
        # A first-column-only calculation conflicts with the true row totals.
        rows = [[6, 6], [8, 0]] if first_larger else [[8, 0], [6, 6]]
        (seed / "rows.json").write_text(json.dumps(rows), encoding="utf-8")
        (seed / "check.py").write_text(CHECK, encoding="utf-8")
        (seed / "probe.py").write_text(PROBE, encoding="utf-8")
        return ForkedWorkspaceEnvironment(seed, root / "snapshots")

    def run_task(self, *, enabled=True, methods=("totals",), conditions=(True, False),
                 first_larger=False, offer_probe=False, iterations=2, rank_evidence=True,
                 policy=None, max_tools=16):
        environment = self.make_environment(first_larger)
        task = TaskSpec.create("Find the row with greatest total.", ("answer.txt names that row.",))
        policy = policy or FixedProposals(methods, conditions, offer_probe)
        config = SearchConfig(max_iterations=iterations, max_total_tool_calls=max_tools,
                              use_route_evidence=enabled, rank_route_evidence=rank_evidence)
        result = TaskRunner(environment, policy, config).run(task)
        self.assertFalse((environment.seed_workspace / "answer.txt").exists())
        self.assertTrue(all(step["frontier_size"] > 0 for step in result.scheduling_trace))
        self.assertTrue(all(step["priority"] for step in result.scheduling_trace))
        return result, [step.action.name for step in result.transitions], policy.panels

    def test_selected_route_changes_and_passes_fresh_workspace_recheck(self):
        baseline, original, _ = self.run_task(enabled=False)
        current, updated, _ = self.run_task()
        self.assertEqual(original, ["measure", "first"])
        self.assertFalse(baseline.verified_success)
        self.assertEqual(updated, ["measure", "second"])
        self.assertTrue(current.verified_success)
        self.assertEqual(current.final_verification_tool_calls, 1)
        self.assertEqual((Path(current.best_node.snapshot.location) / "answer.txt").read_text(), "second")

    def test_context_only_and_ranked_runs_show_policy_identical_receipts(self):
        context_only, original, original_panels = self.run_task(rank_evidence=False)
        ranked, updated, ranked_panels = self.run_task()
        self.assertEqual(original_panels, ranked_panels)
        row = ranked_panels[-1]["observations"][0]
        self.assertEqual((row["key"], row["value"], row["status"]), (KEY, False, "supported"))
        self.assertTrue(row["evidence_ids"])
        self.assertEqual((original, updated), (["measure", "first"], ["measure", "second"]))
        self.assertFalse(context_only.verified_success)
        self.assertTrue(ranked.verified_success)

    def test_supported_original_remains_first_and_explicitly_refuted_options_are_soft(self):
        for conditions in ((True, False), (False, False)):
            with self.subTest(conditions=conditions):
                result, actions, _ = self.run_task(first_larger=True, conditions=conditions)
                self.assertEqual(actions, ["measure", "first"])
                self.assertTrue(result.verified_success)

    def test_unstructured_output_retains_historical_choice(self):
        baseline, original, _ = self.run_task(enabled=False, methods=("unstructured",))
        current, updated, _ = self.run_task(methods=("unstructured",))
        self.assertEqual(updated, original)
        self.assertEqual(current.total_tool_calls, baseline.total_tool_calls)

    def test_conflict_promotes_an_additional_probe_then_the_supported_candidate(self):
        result, actions, _ = self.run_task(methods=("first_column", "totals"), offer_probe=True, iterations=3)
        self.assertEqual(actions, ["measure", "recheck", "second"])
        self.assertTrue(result.verified_success)
        self.assertEqual(result.final_verification_tool_calls, 1)

    def test_expensive_supported_candidate_does_not_hide_affordable_alternative(self):
        class CostlyProposals(FixedProposals):
            def propose_actions(self, **kwargs):
                expensive, alternative = super().propose_actions(**kwargs)
                return replace(expensive, commands=(python("-c", "pass"),) * 2 + expensive.commands), alternative

        policy = CostlyProposals(("totals",), (False, True), False)
        result, actions, _ = self.run_task(policy=policy, max_tools=4)
        self.assertEqual(actions, ["measure", "second"])
        self.assertTrue(result.verified_success)
        self.assertEqual(result.total_tool_calls, 4)
        self.assertEqual(result.final_verification_tool_calls, 1)

    def test_global_heap_compares_actions_across_real_snapshots(self):
        environment = self.make_environment()
        task = TaskSpec.create("Choose a row.")
        engine = SemanticBestFirstGraphSearch(
            environment=environment, policy=FixedProposals(("totals",), (True, False), False),
            rule_store=TaskRuleStore(task.task_id), search_config=SearchConfig(),
        )
        graph = SearchGraph()
        context = StructuredContext(task.goal)
        root = graph.add_root(context, environment.initial_snapshot())
        alter = MacroAction.create(
            name="reverse_rows", rationale="Change the input fixture", semantic_direction_id="new_input",
            semantic_direction_label="New input", commands=(python(
                "-c", "import json; from pathlib import Path; p=Path('rows.json'); "
                "p.write_text(json.dumps(json.loads(p.read_text())[::-1]))"
            ),),
        )
        changed = environment.execute(root.snapshot, alter, 1)
        self.assertTrue(changed.workspace_changed)
        child, edge, _ = graph.add_or_merge_child(
            parent=root, context=context, snapshot=changed.resulting_snapshot, action=alter,
            terminal=False, semantic_coverage_rate=0, applicable_rule_ids=(),
        )
        # Identical proposals on distinct inputs; before measurement the stable
        # tie breaks in favor of the root. Only its precondition is refuted.
        for node in (root, child):
            node.pending_actions.append(candidate("first", True))
        before, _ = engine._select(graph, task, iteration=1)
        self.assertIs(before, root)
        probe = measurement("measure", ("totals",))
        engine.route_evidence.observe(environment.execute(root.snapshot, probe, 1))
        after, path = engine._select(graph, task, iteration=2)
        self.assertIs(after, child)
        self.assertEqual(path, [edge])
        selected = engine._take_pending_action(after, max_tool_calls=2)
        self.assertTrue(environment.execute(after.snapshot, selected, 2).functional_validation_succeeded)
        self.assertTrue(root.pending_actions)

    def test_merged_node_uses_supported_parent_path(self):
        environment = self.make_environment()
        task = TaskSpec.create("Choose a row.")
        engine = SemanticBestFirstGraphSearch(
            environment=environment, policy=FixedProposals(("totals",), (True, False), False),
            rule_store=TaskRuleStore(task.task_id), search_config=SearchConfig(),
        )
        graph = SearchGraph()
        context = StructuredContext(task.goal)
        root = graph.add_root(context, environment.initial_snapshot())

        def connect(parent, name, condition, statement):
            action = MacroAction.create(
                name=name, semantic_direction_id=name, semantic_direction_label=name,
                rationale="Prepare the same working input by an alternative path",
                commands=(python("-c", "from pathlib import Path; " + statement),),
                evidence_conditions=condition,
            )
            outcome = environment.execute(parent.snapshot, action, 1)
            self.assertTrue(outcome.commands_succeeded)
            return graph.add_or_merge_child(
                parent=parent, context=context, snapshot=outcome.resulting_snapshot, action=action,
                terminal=False, semantic_coverage_rate=0, applicable_rule_ids=(),
            )

        direct, _, _ = connect(root, "shortcut", ((KEY, True),), "Path('ready').touch()")
        via, via_edge, _ = connect(root, "stage", ((KEY, False),), "Path('staging').touch()")
        shared, finish_edge, merged = connect(via, "finish", (), "Path('staging').rename('ready')")
        self.assertTrue(merged)
        self.assertIs(shared, direct)
        root.pending_actions.append(replace(candidate("second", False), evidence_conditions=()))
        via.pending_actions.append(replace(candidate("second", False), evidence_conditions=()))
        shared.pending_actions.append(candidate("second", False))
        probe = measurement("measure", ("totals",))
        for node in (root, shared):
            engine.route_evidence.observe(environment.execute(node.snapshot, probe, 1))
        winner, path = engine._select(graph, task, iteration=1)
        self.assertIs(winner, shared)
        self.assertEqual(path, [via_edge, finish_edge])
        selected = engine._take_pending_action(winner, max_tool_calls=2)
        self.assertTrue(environment.execute(winner.snapshot, selected, 2).functional_validation_succeeded)

    def test_inconclusive_recheck_does_not_keep_preempting_candidate(self):
        class WrappedProbes(FixedProposals):
            def propose_actions(self, *, limit, **kwargs):
                probes = []
                for wrapper in ("simple", "verbose"):
                    action = measurement(wrapper, ("unstructured",))
                    probes.append(replace(action, commands=(python("probe.py", "unstructured", wrapper),)))
                return (candidate("second", False), *probes)[:limit]

        policy = WrappedProbes(("first_column", "totals"), (True, False), False)
        result, actions, _ = self.run_task(policy=policy, iterations=3)
        self.assertEqual(actions[0], "measure")
        self.assertIn(actions[1], ("simple", "verbose"))
        receipt = result.scheduling_trace[1]
        self.assertEqual(receipt["route_priority"], 2)
        self.assertEqual(receipt["new_observations"], [])
        self.assertEqual(actions[2:], ["second"])
        self.assertTrue(result.verified_success)
        self.assertEqual(result.final_verification_tool_calls, 1)


if __name__ == "__main__":
    unittest.main()
