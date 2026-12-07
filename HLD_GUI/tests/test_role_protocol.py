"""Contract regression tests use fixed replies and no model or GUI."""
import json
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "experiments"))
from role_protocol import (parse_json, normalize_role, role_schema, role_response_format,
                           role_prompt, context_options, validate_role, normalize_representation)
from task_memory import ACTION_REASON_LIMIT

ACTIONS = [
    {"action_type": "CLICK", "parameters": {
        "x": {"type": float, "range": [0, 1920], "optional": True},
        "y": {"type": float, "range": [0, 1080], "optional": True},
        "num_clicks": {"type": int, "range": [1, 2, 3], "optional": True}}},
    {"action_type": "HOTKEY", "parameters": {
        "keys": {"type": list, "range": [["ctrl", "s", "enter"]]}}},
    {"action_type": "TYPING", "parameters": {"text": {"type": str}}},
    {"action_type": "WAIT"}, {"action_type": "DONE"}, {"action_type": "FAIL"},
]
CONTEXT = {"records": [{"id": "M1"}], "pending_transitions": [{"id": "T2"}],
           "visible_frames": [{"id": "F1"}, {"id": "F2"}]}
# Actual frozen-batch reply, before any GUI action: the old four-field shape omitted memory_review.
FROZEN_PLANNER_REPLY = {
    "subgoal": "Open the Extensions view and start 'Install from VSIX...' for /home/user/test.vsix",
    "steps": ["Click Extensions icon", "Click the '...' menu", "Select 'Install from VSIX...'",
              "Choose /home/user/test.vsix"],
    "uncertainties": ["File dialog layout unknown"],
    "expected_evidence": "A VSIX file-selection dialog appears; after confirming the installed extension is visible",
}


class ParsingTests(unittest.TestCase):
    def test_unique_complete_object_with_prose_and_fences(self):
        value = {"reason": "literal { brace } and [text]", "action": {"action_type": "WAIT"}, "complete": False}
        raw = json.dumps(value)
        fence = chr(96)*3
        for wrapped in [raw, "I will wait.\n" + raw, fence+"json\n"+raw+"\n"+fence, raw+"\nReady."]:
            self.assertEqual(parse_json(wrapped), value)

    def test_nested_fragment_multi_object_arrays_and_truncation_are_rejected(self):
        for text in ['{"outer":{"complete":true}', '{"x":1} {"x":2}',
                     '[{"x":1}]', 'Answer: [{"x":1}]', '{"x":1} ]',
                     '{"x":NaN}', 'The Pick a Color dialog is open. I will type FFFF00.',
                     '{"reason":"quoted \\" before truncation']:
            with self.subTest(text=text), self.assertRaises(ValueError):
                parse_json(text)

    def test_only_presentation_lists_can_merge(self):
        self.assertEqual(parse_json('{"evidence":["a"],"evidence":["b","a"]}'),
                         {"evidence": ["a", "b"]})
        for raw in ['{"keys":["ctrl"],"keys":["s"]}',
                    '{"complete":true,"complete":1}',
                    '{"action":{"action_type":"WAIT"},"action":{"action_type":"CLICK"}}']:
            with self.subTest(raw=raw), self.assertRaises(ValueError):
                parse_json(raw)
        self.assertEqual(parse_json('{"complete":true,"complete":true}'), {"complete": True})


class ContractTests(unittest.TestCase):
    def test_real_four_field_planner_reply_normalizes_only_explicit_empty_memory(self):
        fixed = normalize_role("planner", FROZEN_PLANNER_REPLY, ACTIONS, [64, 48],
                               memory=True, context={"records": []})
        self.assertEqual(fixed, {**FROZEN_PLANNER_REPLY, "memory_review": []})
        self.assertNotIn("memory_review", FROZEN_PLANNER_REPLY)
        for context in (None, {}, {"pending_transitions": []}, {"records": [{"id": "M1"}]}):
            with self.subTest(context=context), self.assertRaisesRegex(ValueError, r"planner\.memory_review"):
                normalize_role("planner", FROZEN_PLANNER_REPLY, ACTIONS, [64, 48],
                               memory=True, context=context)

    def test_empty_transition_omission_normalizes_without_guessing_an_observation(self):
        value = {"assessment": "No previous action", "evidence": [], "signals": {"no_progress": None}}
        fixed = normalize_role("monitor", value, ACTIONS, [64, 48], memory=True,
                               context={"pending_transitions": []})
        self.assertEqual(fixed["observations"], [])
        self.assertEqual(fixed["signals"], {})
        for context in (None, {}, {"records": []}, {"pending_transitions": [{"id": "T1"}]}):
            with self.subTest(context=context), self.assertRaisesRegex(ValueError, r"monitor\.observations"):
                normalize_role("monitor", value, ACTIONS, [64, 48], memory=True, context=context)
        for role, reply, field, context in (
            ("planner", FROZEN_PLANNER_REPLY, "memory_review", {"records": []}),
            ("monitor", value, "observations", {"pending_transitions": []}),
        ):
            with self.subTest(role=role), self.assertRaises(ValueError):
                normalize_role(role, {**reply, field: None}, ACTIONS, [64, 48], memory=True, context=context)

    def test_missing_fields_report_complete_nested_paths(self):
        value = {**FROZEN_PLANNER_REPLY, "memory_review": [{"id": "M1", "decision": "recheck"}]}
        with self.assertRaises(ValueError) as failure:
            normalize_role("planner", value, ACTIONS, [64, 48], memory=True, context=CONTEXT)
        self.assertIn("planner.memory_review[0].new_evidence", str(failure.exception))
        self.assertIn("planner.memory_review[0].reason", str(failure.exception))
        with self.assertRaises(ValueError) as failure:
            validate_role("planner", {"subgoal": "inspect", "unexpected": True})
        self.assertIn("planner.steps", str(failure.exception))
        self.assertIn("planner.uncertainties", str(failure.exception))
        self.assertIn("planner.unexpected", str(failure.exception))

    def test_primary_json_example_comes_from_complete_active_schema(self):
        multiple = {"records": [{"id": "M7"}, {"id": "M9"}],
                    "pending_transitions": [{"id": "T4"}, {"id": "T5"}], "visible_frames": []}
        for role in ("planner", "monitor"):
            for memory in (False, True):
                for context in ({"records": [], "pending_transitions": []}, CONTEXT, multiple):
                    with self.subTest(role=role, memory=memory, context=context):
                        prompt = role_prompt(role, ACTIONS, memory=memory, context=context)
                        raw = prompt.split("Required output JSON shape: ", 1)[1].split(
                            ". Include every displayed", 1)[0]
                        example = json.loads(raw)
                        schema = role_schema(role, ACTIONS, memory=memory, **context_options(context))
                        self.assertEqual(set(example), set(schema["required"]))
                        normalize_role(role, example, ACTIONS, [64, 48], memory=memory, context=context)
                        if memory:
                            field, source, key = (("memory_review", "records", "id") if role == "planner"
                                                  else ("observations", "pending_transitions", "transition_id"))
                            self.assertEqual([entry[key] for entry in example[field]],
                                             [entry["id"] for entry in context[source]])
                        self.assertNotIn("Also return", prompt)

    def test_action_intent_and_completion_are_never_guessed(self):
        for value in [
            {"reason": "done", "complete": True},
            {"reason": "wait", "action": None, "complete": False},
            {"reason": "done", "action": {"action_type": "WAIT"}, "complete": True},
            {"reason": "click", "action": {"action_type": "CLICK", "x": "20", "y": 10}, "complete": False},
            {"reason": "save", "action": {"action_type": "HOTKEY", "key": ["ctrl","s"]}, "complete": False},
            {"reason": "type", "action": {"action_type": "TYPING", "text": None}, "complete": False},
            {"reason": "click", "action": {"action_type": "CLICK", "x": None, "y": 10}, "complete": False},
            {"reason": "wait", "action": {"action_type": "WAIT"}, "complete": False, "actions": []},
            {"reason": "x"*(ACTION_REASON_LIMIT+1), "action": {"action_type": "WAIT"}, "complete": False},
        ]:
            with self.subTest(value=value), self.assertRaises(ValueError):
                normalize_role("solver", value, ACTIONS, [64, 48])

    def test_strict_schema_optional_nulls_are_representation_only(self):
        value = {"reason": "click", "action": {
            "action_type": "CLICK", "x": 20, "y": 10, "num_clicks": None}, "complete": False}
        fixed = normalize_role("solver", value, ACTIONS, [64, 48])
        self.assertNotIn("num_clicks", fixed["action"])
        self.assertIn("num_clicks", value["action"])
        monitor = normalize_role("monitor", {"assessment": "Unknown", "evidence": [],
            "signals": {"replan_requested": None, "no_progress": True}}, ACTIONS, [64, 48])
        self.assertEqual(monitor["signals"], {"no_progress": True})

    def test_actual_structured_plans_keep_all_content_as_text(self):
        # Shapes returned in the frozen batch: none is an executable action.
        steps = [
            {"action": "hotkey", "keys": ["ctrl", "a"], "reason": "Select all text"},
            {"action_type": "CLICK", "x": 597, "y": 555},
            {"action": "wait", "detail": "Observe page load", "target": None},
            "Verify the new view",
        ]
        value = {**FROZEN_PLANNER_REPLY, "steps": steps}
        fixed = normalize_role("planner", value, ACTIONS, [64, 48])
        self.assertEqual([json.loads(item) for item in fixed["steps"][:-1]], steps[:-1])
        self.assertEqual(fixed["steps"][-1], steps[-1])
        self.assertEqual(value["steps"], steps)
        self.assertEqual(normalize_representation("planner", fixed), fixed)
        for invalid in ([], None, True, 123, {}):
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                normalize_role("planner", {**value, "steps": [invalid]}, ACTIONS, [64, 48])

    def test_monitor_record_projection_preserves_observation_but_not_model_counters(self):
        observation = {"source_transition": "T2", "source": "monitor", "outcome": "progress",
                       "condition": "Selection was made", "lesson": "Range visible",
                       "next_probe": "Check format", "id": "M2", "task_id": "task",
                       "created_revision": 2, "updated_revision": 2, "uses": 100,
                       "successes": 100, "failures": 0, "unknowns": 0, "truncated_action_fields": []}
        value = {"assessment": "Selection visible", "evidence": ["Highlight"],
                 "signals": {"completion_claimed": False}, "observations": [observation]}
        fixed = normalize_role("monitor", value, ACTIONS, [64, 48], memory=True, context=CONTEXT)
        self.assertEqual(fixed["observations"], [{"transition_id": "T2", **{
            key: observation[key] for key in ("outcome", "condition", "lesson", "next_probe")}}])
        self.assertEqual(fixed["signals"], {})
        self.assertEqual(value["observations"][0]["uses"], 100)
        for updates in ({"transition_id": "T404"}, {"source_transition": "T404"},
                        {"source": "solver"}, {"alternate_evidence": "invented"}):
            bad = {**value, "observations": [{**observation, **updates}]}
            with self.subTest(updates=updates), self.assertRaises(ValueError):
                normalize_role("monitor", bad, ACTIONS, [64, 48], memory=True, context=CONTEXT)
        for flag in (True, 0, "false"):
            with self.subTest(flag=flag), self.assertRaises(ValueError):
                normalize_role("monitor", {**value, "signals": {"completion_claimed": flag}},
                               ACTIONS, [64, 48], memory=True, context=CONTEXT)

    def test_long_solver_explanation_does_not_block_unchanged_action(self):
        value = {"reason": "Observed blocked route. " * 30,
                 "action": {"action_type": "WAIT"}, "complete": False}
        self.assertGreater(len(value["reason"]), 512)
        self.assertEqual(normalize_role("solver", value, ACTIONS, [64, 48]), value)
        self.assertEqual(role_schema("solver")["properties"]["reason"]["maxLength"], ACTION_REASON_LIMIT)

    def test_empty_evidence_note_is_removed_without_inventing_or_relabeling_evidence(self):
        review = {"id": "M1", "decision": "recheck", "reason": "Check current view",
                  "new_evidence": ["F2"], "new_evidence_note": ""}
        value = {**FROZEN_PLANNER_REPLY, "memory_review": [review]}
        fixed = normalize_role("planner", value, ACTIONS, [64, 48], memory=True, context=CONTEXT)
        self.assertEqual(fixed["memory_review"][0], {k: v for k, v in review.items()
                                                   if k != "new_evidence_note"})
        for updates in ({"new_evidence_note": "Important observation"}, {"new_evidence": ["F0"]}):
            bad = {**value, "memory_review": [{**review, **updates}]}
            with self.subTest(updates=updates), self.assertRaises(ValueError):
                normalize_role("planner", bad, ACTIONS, [64, 48], memory=True, context=CONTEXT)

    def test_prompt_shows_list_types_current_frame_ids_and_future_acceptance_criteria(self):
        prompt = role_prompt("planner", ACTIONS, memory=True, context=CONTEXT)
        example = json.loads(prompt.split("Required output JSON shape: ", 1)[1].split(
            ". Include every displayed", 1)[0])
        self.assertEqual(example["steps"], ["..."])
        self.assertEqual(example["memory_review"][0]["new_evidence"], ["F1"])
        self.assertIn('["F1","F2"]', prompt)
        self.assertIn("allowed_decisions", prompt)
        self.assertIn("retry_eligible_frames", prompt)
        self.assertIn("FUTURE observable acceptance criteria", role_prompt("converter"))
        with self.assertRaisesRegex(ValueError, "converter.completion_evidence"):
            normalize_role("converter", {"requirements": ["Open file"], "completion_evidence": []},
                           ACTIONS, [64, 48])
        bad = {**FROZEN_PLANNER_REPLY, "memory_review": [{"id": "M1", "decision": "recheck",
                "reason": "Old frame", "new_evidence": ["F404"]}]}
        with self.assertRaisesRegex(ValueError, r'expected one of \["F1","F2"\]'):
            normalize_role("planner", bad, ACTIONS, [64, 48], memory=True, context=CONTEXT)

    def test_memory_schema_and_validator_share_visible_references(self):
        value = {"subgoal": "Inspect menu", "steps": ["Open menu"], "uncertainties": [],
                 "expected_evidence": "Dialog appears", "memory_review": [
                     {"id": "M1", "decision": "recheck", "reason": "New layout", "new_evidence": ["F2"]}]}
        fixed = normalize_role("planner", value, ACTIONS, [64, 48], memory=True, context=CONTEXT)
        self.assertEqual(fixed, value)
        schema = role_schema("planner", ACTIONS, memory=True, **context_options(CONTEXT))
        self.assertEqual(schema["properties"]["memory_review"]["items"]["properties"]["id"]["enum"], ["M1"])
        for field, bad in [("id", "M404"), ("decision", "reuse"), ("new_evidence", ["F999"]), ("reason", "x"*513)]:
            bad_value = json.loads(json.dumps(value))
            bad_value["memory_review"][0][field] = bad
            with self.subTest(field=field), self.assertRaises(ValueError):
                normalize_role("planner", bad_value, ACTIONS, [64, 48], memory=True, context=CONTEXT)
        del value["memory_review"]
        with self.assertRaises(ValueError):
            normalize_role("planner", value, ACTIONS, [64, 48], memory=True, context=CONTEXT)

    def test_monitor_observation_references_pending_transition(self):
        value = {"assessment": "Scroll failed", "evidence": ["No movement"],
                 "signals": {"no_progress": True}, "observations": [{
                     "transition_id": "T2", "outcome": "no_progress", "condition": "Menu open",
                     "lesson": "Wheel did not move list", "next_probe": "Check focus"}]}
        self.assertEqual(normalize_role("monitor", value, ACTIONS, [64, 48],
                                      memory=True, context=CONTEXT), value)
        value["observations"][0]["transition_id"] = "T3"
        with self.assertRaises(ValueError):
            normalize_role("monitor", value, ACTIONS, [64, 48], memory=True, context=CONTEXT)

    def test_no_visible_memory_allows_only_empty_reviews(self):
        value = {"subgoal": "Inspect", "steps": [], "uncertainties": [],
                 "expected_evidence": "Menu", "memory_review": []}
        normalize_role("planner", value, ACTIONS, [64, 48], memory=True, context={})
        value["memory_review"] = [{"id":"M1", "decision":"apply", "reason":"guess", "new_evidence":[]}]
        with self.assertRaises(ValueError):
            normalize_role("planner", value, ACTIONS, [64, 48], memory=True, context={})

    def test_modes_are_explicit_and_strict_schema_recurses(self):
        self.assertIsNone(role_response_format("solver", ACTIONS, mode="text"))
        self.assertEqual(role_response_format("solver", ACTIONS), {"type":"json_object"})
        response = role_response_format("solver", ACTIONS, mode="json_schema")
        self.assertTrue(response["json_schema"]["strict"])
        def check(schema):
            if schema.get("type") == "object":
                self.assertEqual(set(schema["required"]), set(schema["properties"]))
                self.assertFalse(schema["additionalProperties"])
                for field in schema["properties"].values(): check(field)
            for choice in schema.get("anyOf", []): check(choice)
            if "items" in schema: check(schema["items"])
        check(response["json_schema"]["schema"])
        choices=response["json_schema"]["schema"]["properties"]["action"]["anyOf"]
        click=next(choice for choice in choices if choice.get("properties",{}).get("action_type",{}).get("enum")==["CLICK"])
        self.assertIn({"type":"null"}, click["properties"]["num_clicks"]["anyOf"])
        with self.assertRaises(ValueError): role_response_format("solver", ACTIONS, mode="auto")

    def test_memory_instructions_are_host_feature_not_candidate_prompt(self):
        self.assertNotIn('"memory_review"', role_prompt("planner", memory=False))
        self.assertIn('"memory_review"', role_prompt("planner", memory=True))
        self.assertIn("Never copy historical coordinates", role_prompt("planner", memory=True))
        self.assertIn('"observations"', role_prompt("monitor", memory=True))
        self.assertIn("Allowed action protocol", role_prompt("solver", ACTIONS))


if __name__ == "__main__":
    unittest.main()

