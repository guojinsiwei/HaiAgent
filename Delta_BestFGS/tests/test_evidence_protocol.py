"""Exercise the actual planner and parser with recorded-format model answers."""

from copy import deepcopy
import unittest

from evidence_bestfgs.models import ModelCallError, StructuredContext, TaskSpec
from evidence_bestfgs.retrac_adapter import RetracModelConfig, RetracPolicyAdapter, SYSTEM_PROMPT


def proposal(**fields):
    return {
        "name": "inspect", "rationale": "count records in the input",
        "semantic_direction_id": "inspect", "semantic_direction_label": "Inspect input",
        "intent": "explore",
        "commands": [{"argv": ["python", "count.py"], "description": "measure record count"}],
        **fields,
    }


def initial(action):
    return {
        "semantic_directions": [{
            "direction_id": "inspect", "label": "Inspect input", "status": "unexplored",
            "evidence": [],
        }],
        "bootstrap_action": action,
    }


class Responses:
    def __init__(self, *responses):
        self.responses = iter(responses)
        self.requests = []

    def complete_json(self, **request):
        self.requests.append(request)
        return next(self.responses)


class EvidenceProtocolTest(unittest.TestCase):
    def setUp(self):
        self.config = RetracModelConfig(model_name="offline", api_key="fixture",
                                        base_url="https://offline.invalid", parse_attempts=1)
        task = TaskSpec("sample", "Count records", ("Report the count",))
        self.args = dict(task=task, context=StructuredContext(task_goal=task.goal),
                         rules=(), limit=1)

    def test_bootstrap_and_followup_use_panel_and_parse_typed_fields(self):
        client = Responses(initial(proposal(observation_keys=["records", "valid", "records"])),
                           {"actions": [proposal(evidence_conditions={"records": 2, "valid": False})]})
        adapter = RetracPolicyAdapter(self.config, client)
        action = adapter.propose_initial_plan(**self.args, budget_status={"route_evidence": {}})
        self.assertEqual(action.bootstrap_action.observation_keys, ("records", "valid"))
        panel = {"observations": [{"key": "records", "status": "contested",
                                   "value": None, "evidence_ids": ["E8", "E11"]}]}
        followup, = adapter.propose_actions(**self.args, budget_status={"route_evidence": panel})
        conditions = dict(followup.evidence_conditions)
        self.assertIs(conditions["valid"], False)
        self.assertIs(type(conditions["records"]), int)
        self.assertEqual(conditions["records"], 2)
        self.assertIn("E11", client.requests[-1]["user_prompt"])
        for request in client.requests:
            instructions = request["user_prompt"].split("Runtime input", 1)[0]
            for field in ("observation_keys", "evidence_conditions", "MCTS_OBSERVATION ", "stdout"):
                self.assertIn(field, instructions)
            self.assertNotIn("reason only from semantic directions", request["system_prompt"])

    def test_ablation_uses_legacy_prompts_and_legacy_actions_remain_valid(self):
        client = Responses(initial(proposal()), {"actions": [proposal()]},
                           {"actions": [proposal(observation_keys=["records"])]})
        adapter = RetracPolicyAdapter(self.config, client)
        baseline = adapter.propose_initial_plan(**self.args).bootstrap_action
        legacy, = adapter.propose_actions(**self.args, budget_status={"maximum_commands_for_next_action": 1})
        self.assertEqual(legacy, baseline)
        self.assertEqual((legacy.evidence_conditions, legacy.observation_keys), ((), ()))
        for request in client.requests:
            self.assertEqual(request["system_prompt"], SYSTEM_PROMPT)
            for field in ("observation_keys", "evidence_conditions", "MCTS_OBSERVATION", "route_evidence"):
                self.assertNotIn(field, request["user_prompt"])
        annotated, = adapter.propose_actions(**self.args, budget_status={"route_evidence": {}})
        self.assertEqual(annotated.signature(), baseline.signature())

    def test_mixed_batch_keeps_an_affordable_valid_sibling_without_retry(self):
        good = proposal()
        expensive = proposal(commands=good["commands"] * 2)
        malformed = proposal(applied_rule_ids=["missing-rule"])
        for extra in ({}, {"route_evidence": {}}):
            client = Responses({"actions": [deepcopy(expensive), deepcopy(malformed), good]})
            adapter = RetracPolicyAdapter(self.config, client)
            found, = adapter.propose_actions(**self.args, budget_status={
                "maximum_commands_for_next_action": 1, **extra,
            })
            self.assertEqual(found.name, good["name"])
            self.assertEqual(len(client.requests), 1)

    def test_invalid_candidate_cannot_be_silently_truncated_or_lose_a_guard(self):
        for raw, expected in (
            (proposal(commands=proposal()["commands"] * 5), "current runtime budget"),
            (proposal(intent="candidate"), "independent verification_commands"),
            (proposal(applied_rule_ids=["absent"]), "outside the retrieved candidates"),
            (proposal(evidence_conditions={"count": 2, "wrong": []}), "evidence_conditions"),
            (proposal(observation_keys=["count", None]), "observation_keys"),
        ):
            with self.subTest(expected=expected):
                adapter = RetracPolicyAdapter(self.config, Responses({"actions": [raw]}))
                with self.assertRaisesRegex(ModelCallError, expected):
                    adapter.propose_actions(**self.args, budget_status={"route_evidence": {}})
