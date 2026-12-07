"""Offline wire-contract checks for v4's five fixed role request layouts."""
import base64
from copy import deepcopy
import json
from types import SimpleNamespace
import unittest
from unittest.mock import Mock

from sage3 import OpenCUAClient, Settings, run
from sage3.client import request_text
from sage3.roles import INSTRUCTIONS
from test_sage3 import Desktop, Model, png


def sections(content):
    return [json.loads(part["text"].split("\n", 1)[1]) for part in content[:2]]


class RequestLayoutTests(unittest.TestCase):
    def test_all_five_roles_keep_prefix_under_dynamic_changes(self):
        for role in ("converter", "planner", "solver", "monitor", "critic"):
            with self.subTest(role=role):
                first = dict(original_task="保存中文文档", contract={"constraints": [], "obligations": ["保存"]},
                             criteria=[{"requirement": "保存"}], mode="completion", phase="review",
                             plan="old", recent=[1], latest=1, monitor={"progress": False}, feedback="old",
                             checkpoints=[{"item": "文件", "status": "pending", "evidence": "未保存"}],
                             failed_routes=[], untrusted_claim="done", current_frame_id="old",
                             available_frames=["old"], observed_frame_ids=["old"])
                second = deepcopy(first)
                for key in ("plan", "recent", "latest", "monitor", "feedback", "checkpoints", "failed_routes",
                            "untrusted_claim", "current_frame_id", "available_frames", "observed_frame_ids"):
                    second[key] = {"changed": key}
                second["format_feedback"] = "retry schema"
                before = deepcopy(first)
                a, b = request_text(role, first), request_text(role, second)
                self.assertEqual(a[0], b[0])
                self.assertNotEqual(a[1], b[1])
                for payload, original in ((a, first), (b, second)):
                    context, current = sections(payload)
                    self.assertFalse(context.keys() & current.keys())
                    self.assertEqual({**context, **current}, original)
                    self.assertNotIn("checkpoints", context)
                self.assertEqual(first, before)

    def test_canonical_mapping_order_preserves_lists_and_unknown_fields(self):
        a = dict(original_task="task", contract={"b": [2, 1], "a": "value"}, future_field={"z": 1, "a": 2})
        b = dict(future_field={"a": 2, "z": 1}, contract={"a": "value", "b": [2, 1]}, original_task="task")
        self.assertEqual(request_text("solver", a), request_text("solver", b))
        context, current = sections(request_text("solver", a))
        self.assertEqual(context["contract"]["b"], [2, 1])
        self.assertIn("future_field", current)
        self.assertTrue(request_text("solver", a)[0]["text"].startswith('Task context\n{"original_task":'))

    def test_changed_context_is_never_reused_or_frozen(self):
        state = dict(original_task="task A", contract={"obligations": ["A"]})
        original = request_text("solver", state)
        for key, value in (("original_task", "task B"), ("contract", {"obligations": ["B"]})):
            self.assertNotEqual(original[0], request_text("solver", {**state, key: value})[0])
        self.assertEqual(original, request_text("solver", state))
        self.assertEqual(sections(request_text("solver", {})), [{}, {}])

    def test_critic_criteria_and_review_keep_claims_dynamic(self):
        criteria = dict(original_task="task", phase="criteria", mode="completion")
        context, current = sections(request_text("critic", criteria))
        self.assertNotIn("criteria", context)
        self.assertEqual(current, {"phase": "criteria"})
        review = {**criteria, "phase": "review", "criteria": [{"check": "saved"}], "untrusted_claim": "done"}
        context, current = sections(request_text("critic", review))
        self.assertEqual(context["criteria"], review["criteria"])
        self.assertEqual(current, {"phase": "review", "untrusted_claim": "done"})
        changed = {**review, "criteria": [{"check": "reopened"}]}
        self.assertNotEqual(request_text("critic", review)[0], request_text("critic", changed)[0])

    def test_auxiliary_roles_keep_existing_format(self):
        state = {"quoted_reply": "untrusted", "graph": ["solver"]}
        for role in ("repair", "evolution"):
            self.assertEqual(request_text(role, state), [{"type": "text", "text": json.dumps(state, ensure_ascii=False)}])

    def test_transport_preserves_role_instructions_images_limits_and_usage(self):
        sdk = Mock()
        sdk.chat.completions.create.return_value = SimpleNamespace(
            usage=SimpleNamespace(prompt_tokens=100, completion_tokens=20), id="req-1", model="offline",
            choices=[SimpleNamespace(message=SimpleNamespace(content="ok"), finish_reason="stop")])
        settings = Settings()
        client = OpenCUAClient(base_url="http://unused", api_key="offline", settings=settings, client=sdk)
        frames = [("Earlier screen", png("white")), ("Current screen", png("green"))]
        for role in ("converter", "planner", "solver", "monitor", "critic"):
            reply = client.complete(role, {"original_task": "task"}, frames)
            sent = sdk.chat.completions.create.call_args.kwargs
            self.assertTrue(sent["messages"][0]["content"].startswith(INSTRUCTIONS[role]))
            self.assertEqual((sent["max_tokens"], sent["reasoning_effort"], sent["temperature"]),
                             (settings.max_tokens, settings.reasoning_effort, 0))
            self.assertEqual((reply.input_tokens, reply.output_tokens, reply.request_id), (100, 20, "req-1"))
            content = sent["messages"][1]["content"]
            for index, (label, image) in enumerate(frames):
                self.assertEqual(content[2 + index * 2], {"type": "text", "text": label})
                spec = content[3 + index * 2]["image_url"]
                self.assertEqual(base64.b64decode(spec["url"].split(",", 1)[1]), image)
                self.assertEqual(spec.get("detail"), None if role == "solver" else "high")
        count = sdk.chat.completions.create.call_count
        with self.assertRaises(ValueError):
            client.complete("solver", {}, [("bad", b"not PNG")])
        self.assertEqual(sdk.chat.completions.create.call_count, count)

    def test_full_episode_wire_roundtrip_preserves_five_role_workflow(self):
        oracle = Model()
        system_roles = {}
        sdk = Mock()

        def respond(**kwargs):
            messages = kwargs["messages"]
            system = messages[0]["content"]
            role = next(role for role in ("converter", "planner", "solver", "monitor", "critic")
                        if system.startswith(INSTRUCTIONS[role]))
            if role in system_roles:
                self.assertEqual(system_roles[role], system)
            system_roles[role] = system
            context, current = sections(messages[1]["content"])
            reply = oracle.complete(role, {**context, **current}, [])
            return SimpleNamespace(usage=SimpleNamespace(prompt_tokens=reply.input_tokens,
                                                        completion_tokens=reply.output_tokens),
                choices=[SimpleNamespace(message=SimpleNamespace(content=reply.text), finish_reason="stop")])

        sdk.chat.completions.create.side_effect = respond
        client = OpenCUAClient(base_url="http://unused", api_key="offline", client=sdk)
        result = run("make green", Desktop(), client)
        self.assertEqual(result.status, "verified")
        self.assertEqual([role for role, _, _ in oracle.requests],
                         ["converter", "planner", "solver", "monitor", "solver", "critic", "critic"])
        self.assertEqual((result.calls, result.actions), (7, 1))


if __name__ == "__main__":
    unittest.main()
