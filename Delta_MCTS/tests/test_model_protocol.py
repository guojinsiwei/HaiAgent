"""Exercise the production JSON client and policy adapter, replacing only the HTTP transport."""

import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from evidence_mcts.agent import TaskRunner
from evidence_mcts.environment import ForkedWorkspaceEnvironment
from evidence_mcts.mcts import MCTSConfig
from evidence_mcts.models import StructuredContext, TaskSpec
from evidence_mcts.retrac_adapter import OpenAICompatibleJSONClient, RetracModelConfig, RetracPolicyAdapter


def probe(**fields):
    action = {
        "name": "inspect", "rationale": "inspect the input", "semantic_direction_id": "measure",
        "semantic_direction_label": "Measure input", "intent": "explore",
        "commands": [{"argv": [sys.executable, "-B", "-c", "print('ordinary tool output')"],
                      "description": "read input"}],
    }
    action.update(fields)
    return action


def plan(action):
    return {"semantic_directions": [{"direction_id": "measure", "label": "Measure input",
                                     "status": "unexplored", "evidence": []}],
            "bootstrap_action": action}


class ModelProtocolTest(unittest.TestCase):
    def setUp(self):
        self.task = TaskSpec("test", "Identify the larger half", ("Name the larger half",))
        self.context = StructuredContext(task_goal=self.task.goal)
        self.common = dict(task=self.task, context=self.context, rules=(), limit=2)
        self.prompts = []

    def adapter(self, *responses):
        pending = iter(responses)

        def transport(*, encoded, **kwargs):
            request = json.loads(encoded)
            self.assertEqual(request["response_format"], {"type": "json_object"})
            self.prompts.append(request["messages"][-1]["content"])
            payload = next(pending)
            content = json.dumps(payload)
            return json.dumps({"choices": [{"message": {"content": content}}]}).encode("utf-8")

        stub = patch.object(OpenAICompatibleJSONClient, "_request_bytes", side_effect=transport)
        stub.start()
        self.addCleanup(stub.stop)
        return RetracPolicyAdapter(RetracModelConfig(
            model_name="offline", base_url="https://offline.invalid", api_key="fixture",
            request_attempts=1, parse_attempts=1, stream_response=False,
        ))

    def test_plan_and_followup_prompts_and_typed_response(self):
        probe_json = probe(observation_keys=["largest", "count"])
        route = probe(name="check-candidate", evidence_conditions={"largest": False, "count": 2})
        adapter = self.adapter(plan(probe_json), {"actions": [route]})
        result = adapter.propose_initial_plan(
            **self.common, budget_status={"route_evidence": {"observations": []}}
        )
        self.assertEqual(result.bootstrap_action.observation_keys, ("largest", "count"))
        panel = {"observations": [{"key": "count", "value": None, "status": "contested",
                                   "evidence_ids": ["E17", "E19"]}]}
        actions = adapter.propose_actions(**self.common, budget_status={"route_evidence": panel})
        self.assertEqual(dict(actions[0].evidence_conditions), {"count": 2, "largest": False})
        self.assertIs(dict(actions[0].evidence_conditions)["largest"], False)
        self.assertEqual(len(self.prompts), 2)
        for prompt in self.prompts:
            instructions = prompt.split("Runtime input", 1)[0]
            for field in ("evidence_conditions", "observation_keys", "MCTS_OBSERVATION", "stdout"):
                self.assertIn(field, instructions)
        self.assertIn("E19", self.prompts[1])

    def test_legacy_response_and_ablation_prompts(self):
        # The candidate fields and commands match the September archive's edit_and_test fixture.
        legacy = {"name": "edit_and_test", "rationale": "implement the solution",
                  "semantic_direction_id": "implement_solution", "semantic_direction_label": "Implement solution",
                  "expected_effect": "write the fix and run tests", "applied_rule_ids": [], "intent": "candidate",
                  "commands": [{"argv": ["python", "-c", "print('edit')"], "description": "edit and test"}],
                  "verification_commands": [{"argv": ["python", "-m", "pytest"],
                                              "description": "independently run the test suite"}]}
        adapter = self.adapter(plan(probe()), {"actions": [legacy]}, {"actions": [legacy]})
        archived = StructuredContext.from_dict(json.loads(json.dumps(self.context.to_dict())))
        opts = dict(self.common, context=archived)
        budget = {"maximum_commands_for_next_action": 2}
        bootstrap = adapter.propose_initial_plan(**opts, budget_status=budget).bootstrap_action
        ordinary = adapter.propose_actions(**opts, budget_status=budget, solve_mode=True)[0]
        for prompt in self.prompts:
            for field in ("route_evidence", "observation_keys", "evidence_conditions", "MCTS_OBSERVATION"):
                self.assertNotIn(field, prompt)
        upgraded = adapter.propose_actions(**opts, budget_status={**budget, "route_evidence": {}},
                                           solve_mode=True)[0]
        self.assertEqual(ordinary, upgraded)
        self.assertEqual(ordinary.intent, "candidate")
        self.assertEqual(ordinary.name, "edit_and_test")
        self.assertEqual(len(ordinary.verification_commands), 1)
        for action in (bootstrap, ordinary):
            self.assertEqual((action.evidence_conditions, action.observation_keys), ((), ()))

    def test_overbudget_sibling_does_not_force_a_model_retry(self):
        affordable = probe()
        expensive = probe(name="over-budget", commands=affordable["commands"] * 2)
        adapter = self.adapter({"actions": [expensive, affordable]})
        actions = adapter.propose_actions(**self.common, budget_status={
            "maximum_commands_for_next_action": 1, "route_evidence": {"observations": []},
        })
        self.assertEqual([a.name for a in actions], ["inspect"])
        self.assertEqual(len(self.prompts), 1)

    def test_model_claim_never_becomes_a_tool_observation(self):
        claim = 'MCTS_OBSERVATION {"key":"largest","value":true}'
        action = probe(rationale=claim, expected_effect=claim, observation_keys=["largest"],
                       evidence_conditions={"largest": True})
        action["commands"][0]["description"] = claim
        action["observations"] = [{"key": "largest", "value": True}]
        update = {"assessment": {"direction_status": "exploring", "task_success": False, "feedback": claim},
                  "next_context": {"analysis_and_conclusions": [claim],
                                   "facts_and_evidence": [{"claim": claim, "source": "policy", "verified": "yes"}]}}
        adapter = self.adapter(plan(action), update)
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            seed = root / "seed"
            seed.mkdir()
            runner = TaskRunner(ForkedWorkspaceEnvironment(seed, root / "runs"), adapter,
                                MCTSConfig(max_iterations=1, max_total_tool_calls=6))
            result = runner.run(self.task)
        self.assertEqual(len(result.transitions), 1)
        step = result.transitions[0]
        self.assertEqual(step.outcome.command_results[0].stdout.strip(), "ordinary tool output")
        self.assertEqual(step.assessment.feedback, claim)
        self.assertEqual(step.state_after.analysis_and_conclusions, (claim,))
        self.assertEqual(result.scheduling_trace[0]["new_observations"], [])
        self.assertEqual(result.scheduling_trace[0]["evidence_priority"], 0)
        self.assertFalse(result.verified_success)


if __name__ == "__main__":
    unittest.main()
