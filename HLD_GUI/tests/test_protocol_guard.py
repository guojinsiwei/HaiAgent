from pathlib import Path
import json
import sys
from types import SimpleNamespace
import unittest

EXPERIMENTS = Path(__file__).resolve().parents[1] / "experiments"
sys.path.insert(0, str(EXPERIMENTS))
try:
    from protocol_guard import ProtocolGuard
finally:
    sys.path.pop(0)

from hld_gui import Usage


class Client:
    def __init__(self, text, finish="stop", choice_count=1):
        self.text, self.calls, self.usage = text, 0, Usage(100, 20)
        self.cached_tokens, self.unknown, self.request = 40, 0, None
        self.finish, self.choice_count = finish, choice_count
    def create(self, **kwargs):
        self.calls += 1; self.request = kwargs
        response = SimpleNamespace(choices=[SimpleNamespace(finish_reason=self.finish,
            message=SimpleNamespace(content=self.text)) for _ in range(self.choice_count)])
        return response, Usage(100, 20)


class ProtocolGuardTests(unittest.TestCase):
    def test_structured_plan_repair_preserves_all_step_details(self):
        step = {"step": 1, "action": "Inspect the menu", "expected_evidence": "Visible labels"}
        original = {"subgoal": "inspect", "steps": [step], "uncertainties": [],
                    "expected_evidence": "menu"}
        corrected = {**original, "steps": [json.dumps(step, ensure_ascii=False, sort_keys=True,
                                                      separators=(",", ":"))]}
        client = Client(json.dumps(corrected))
        guard = ProtocolGuard(client, {"model": "fixture"})
        output = guard.repair("planner", json.dumps(original), "step must be text", action_space=[],
                              screen_size=[64, 48], deadline=10**9)
        self.assertEqual(json.loads(json.loads(output)["steps"][0]), step)
        self.assertEqual((client.calls, guard.interventions), (1, 1))

    def test_structured_plan_repair_cannot_discard_a_constraint(self):
        original = {"subgoal": "save", "steps": [{"action": "Save file", "format": "xlsx"}],
                    "uncertainties": [], "expected_evidence": "saved file"}
        client = Client(json.dumps({**original, "steps": ["Save file"]}))
        guard = ProtocolGuard(client, {"model": "fixture"})
        with self.assertRaisesRegex(ValueError, "changed decision content"):
            guard.repair("planner", json.dumps(original), "step must be text", action_space=[],
                         screen_size=[64, 48], deadline=10**9)
        self.assertEqual((client.calls, guard.interventions), (1, 0))

    def test_missing_nested_memory_decision_never_calls_maintenance(self):
        original = {"subgoal": "inspect", "steps": [], "uncertainties": [],
                    "expected_evidence": "menu", "memory_review": [
                        {"id": "M1", "reason": "inspect again", "new_evidence": []}]}
        client = Client("{}")
        guard = ProtocolGuard(client, {"model": "fixture"})
        with self.assertRaisesRegex(ValueError, "Missing role content"):
            guard.repair("planner", json.dumps(original), "missing decision", action_space=[],
                         screen_size=[64, 48], deadline=10**9, memory=True,
                         context={"records": [{"id": "M1"}]})
        self.assertEqual(client.calls, 0)

    def test_invalid_repaired_contract_is_not_counted_as_intervention(self):
        # The guard may fix presentation, but cannot report success while a
        # provided reference remains outside the actual observation contract.
        original = {"subgoal": "inspect", "steps": [], "uncertainties": [],
                    "expected_evidence": "menu", "memory_review": [{
                        "id": "M1", "decision": "recheck", "reason": "look again",
                        "new_evidence": ["F1"]}]}
        client = Client(json.dumps(original))
        guard = ProtocolGuard(client, {"model": "fixture"})
        with self.assertRaisesRegex(ValueError, "new_evidence"):
            guard.repair("planner", json.dumps(original), "stale reference", action_space=[],
                         screen_size=[64, 48], deadline=10**9, memory=True,
                         context={"records": [{"id": "M1"}], "visible_frames": ["F2"]})
        self.assertEqual(guard.interventions, 0)

    def test_memory_repair_uses_same_visible_reference_contract_and_format(self):
        client = Client(json.dumps({"subgoal":"inspect","steps":[],"uncertainties":[],
            "expected_evidence":"menu","memory_review":[{"id":"M2","decision":"recheck",
            "reason":"compare menu","new_evidence":[]}]}))
        guard = ProtocolGuard(client, {"model": "fixture", "protocol_guard_response_format": "json_schema"})
        context = {"records": [{"id": "M2"}], "visible_frames": ["F4"], "pending_transitions": []}
        guard.repair("planner", client.text, "format error", action_space=[],
                     screen_size=[64, 48], deadline=10**9, memory=True, context=context)
        schema = client.request["response_format"]["json_schema"]["schema"]
        review = schema["properties"]["memory_review"]
        self.assertEqual(review["items"]["properties"]["id"]["enum"], ["M2"])
        self.assertEqual(review["minItems"], 1)
        self.assertIn("Do not invent missing memory decisions", client.request["messages"][0]["content"])
        self.assertEqual(client.calls, 1)

    def test_solver_repair_receives_parameter_types_ranges_and_optional_fields(self):
        actions = [
            {"action_type": "HOTKEY", "parameters": {
                "keys": {"type": list, "range": [["ctrl", "s", "enter"]]}}},
            {"action_type": "TYPING", "parameters": {"text": {"type": str}}},
            {"action_type": "CLICK", "parameters": {
                "x": {"type": float, "range": [0, 1920], "optional": True}}},
            {"action_type": "DONE"}, {"action_type": "FAIL"},
        ]
        client = Client('{"reason":"save","action":{"action_type":"HOTKEY","keys":["ctrl","s"]},"complete":false}')
        guard = ProtocolGuard(client, {"model": "fixture"})
        guard.repair("solver", client.text, "format error", action_space=actions,
                     screen_size=[64, 48], deadline=10**9)
        system = client.request["messages"][0]["content"]
        protocol = system.split("only these actions/parameters: ", 1)[1].split(", screen_size=", 1)[0]
        specification = {item["action_type"]: item["parameters"] for item in json.loads(protocol)}
        self.assertEqual(set(specification), {"HOTKEY", "TYPING", "CLICK"})
        self.assertEqual(specification["HOTKEY"], {"keys": {"type": "list", "range": [["ctrl", "s", "enter"]]}})
        self.assertEqual(specification["TYPING"], {"text": {"type": "str"}})
        self.assertEqual(specification["CLICK"], {"x": {"type": "float", "range": [0, 1920], "optional": True}})
        self.assertIs(actions[0]["parameters"]["keys"]["type"], list)
        self.assertIn("do not solve the task again", system)
        self.assertEqual(client.calls, 1)

    def test_separate_accounting_and_exact_rewrite_prompt(self):
        client = Client('{"accepted":false,"evidence":[],"missing":["save"]}')
        guard = ProtocolGuard(client, {"model":"fixture"})
        fixed = guard.repair("critic", client.text, "duplicate", action_space=[], screen_size=[64,48], deadline=10**9)
        self.assertIn('accepted', fixed)
        self.assertEqual(guard.accounting, dict(api_calls=1,
            usage=dict(input_tokens=100, output_tokens=20), cached_input_tokens=40,
            unknown_requests=0, interventions=1))
        self.assertEqual(client.request["messages"][1]["role"], "user")
        self.assertIn("Preserve", client.request["messages"][0]["content"])

    def test_missing_solver_intent_never_calls_maintenance(self):
        client = Client('{"reason":"save","action":{"action_type":"HOTKEY","keys":["ctrl","s"]},"complete":false}')
        guard = ProtocolGuard(client, {"model": "fixture"})
        for original in ("Press Ctrl+S", '{"reason":"save","complete":false}',
                         '{"reason":"save","complete":false,"action":null}',
                         '{"reason":"save","complete":false,"action":{}'):
            with self.subTest(original=original), self.assertRaises(ValueError):
                guard.repair("solver", original, "invalid", action_space=[],
                             screen_size=[64,48], deadline=10**9)
        self.assertEqual(client.calls, 0)

    def test_guard_cannot_change_action_coordinates_or_completion(self):
        actions = [{"action_type": "CLICK", "parameters": {
            "x": {"type": float}, "y": {"type": float}}}]
        original = {"reason": "open", "action": {"action_type": "CLICK", "x": 1, "y": 2}, "complete": False}
        for changed in ({**original, "action": {"action_type": "CLICK", "x": 4, "y": 2}},
                        {**original, "action": None, "complete": True}):
            client = Client(json.dumps(changed))
            guard = ProtocolGuard(client, {"model": "fixture"})
            with self.subTest(changed=changed), self.assertRaisesRegex(ValueError, "decision content"):
                guard.repair("solver", json.dumps(original), "format error", action_space=actions,
                             screen_size=[64,48], deadline=10**9)
            self.assertEqual(client.calls, 1)
            self.assertEqual(guard.interventions, 0)

    def test_guard_cannot_invent_experience_review(self):
        original = {"subgoal": "inspect", "steps": [], "uncertainties": [],
                    "expected_evidence": "menu", "memory_review": []}
        changed = {**original, "memory_review": [{"id": "M1", "decision": "apply",
                    "reason": "same", "new_evidence": []}]}
        client = Client(json.dumps(changed))
        guard = ProtocolGuard(client, {"model": "fixture"})
        with self.assertRaises(ValueError):
            guard.repair("planner", json.dumps(original), "missing review", action_space=[],
                         screen_size=[64,48], deadline=10**9, memory=True,
                         context={"records": [{"id": "M1"}]})
        self.assertEqual(client.calls, 0)

    def test_guard_cannot_fabricate_completion_evidence(self):
        original = {"accepted": True, "evidence": [], "missing": []}
        client = Client(json.dumps({**original, "evidence": ["saved file visible"]}))
        guard = ProtocolGuard(client, {"model": "fixture"})
        with self.assertRaises(ValueError):
            guard.repair("critic", json.dumps(original), "missing evidence", action_space=[],
                         screen_size=[64,48], deadline=10**9)
        self.assertEqual(client.calls, 0)

    def test_guard_cannot_change_existing_experience_review(self):
        original = {"subgoal":"inspect", "steps":[], "uncertainties":[],
            "expected_evidence":"menu", "memory_review":[{"id":"M1", "decision":"recheck",
            "reason":"compare menu", "new_evidence":[]}]}
        changed = json.loads(json.dumps(original))
        changed["memory_review"][0]["decision"] = "apply"
        client = Client(json.dumps(changed))
        guard = ProtocolGuard(client, {"model": "fixture"})
        with self.assertRaisesRegex(ValueError, "decision content") as rejected:
            guard.repair("planner", json.dumps(original), "format", action_space=[],
                         screen_size=[64,48], deadline=10**9, memory=True,
                         context={"records": [{"id": "M1"}]})
        self.assertEqual(rejected.exception.corrected, client.text)
        self.assertEqual(client.calls, 1)

    def test_incomplete_repair_preserves_raw_text_and_multiple_choices(self):
        original = '{"reason":"","action":{"action_type":"WAIT"},"complete":false}'
        for finish, count in (("length", 1), ("stop", 2)):
            client = Client('{"reason":"unfinished', finish=finish, choice_count=count)
            guard = ProtocolGuard(client, {"model": "fixture"})
            with self.subTest(finish=finish, count=count), self.assertRaisesRegex(
                    ValueError, "Incomplete protocol repair") as rejected:
                guard.repair("solver", original, "empty reason", action_space=[{"action_type":"WAIT"}],
                             screen_size=[64,48], deadline=10**9)
            expected = client.text if count == 1 else [{"finish_reason": finish,
                "text": client.text} for _ in range(count)]
            self.assertEqual(rejected.exception.corrected, expected)
            self.assertEqual(client.calls, 1)
            self.assertEqual(guard.interventions, 0)

    def test_ambiguous_actions_do_not_enter_guard(self):
        source = {"reason": "wait", "action": {"action_type": "WAIT"}, "complete": False,
                  "actions": [{"action_type": "CLICK", "x": 1, "y": 2}]}
        client = Client("{}")
        guard = ProtocolGuard(client, {"model": "fixture"})
        with self.assertRaisesRegex(ValueError, "Ambiguous behavior"):
            guard.repair("solver", json.dumps(source), "ambiguous", action_space=[],
                         screen_size=[64,48], deadline=10**9)
        self.assertEqual(client.calls, 0)


if __name__ == "__main__": unittest.main()
