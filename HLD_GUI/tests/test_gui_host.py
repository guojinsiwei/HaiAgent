"""Experimental GUI host contracts with fake SDK/environment; no paid calls."""
from dataclasses import asdict
from importlib import util
from io import BytesIO
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from time import monotonic
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from hld_gui import Artifact, Episode, RoleRequest, Usage

_path = Path(__file__).resolve().parents[1] / "experiments" / "gui_host.py"
sys.path.insert(0, str(_path.parent))
_spec = util.spec_from_file_location("gui_host", _path)
host_module = util.module_from_spec(_spec)
_spec.loader.exec_module(host_module)
sys.path.insert(0, str(_path.parent))
try:
    from protocol_guard import ProtocolGuard
finally:
    sys.path.pop(0)

# Matches the installed upstream computer_13 parameter types and nesting.
ACTIONS = [
    {"action_type": "CLICK", "parameters": {
        "button": {"type": str, "range": ["left", "right", "middle"], "optional": True},
        "x": {"type": float, "range": [0, 1920], "optional": True},
        "y": {"type": float, "range": [0, 1080], "optional": True},
        "num_clicks": {"type": int, "range": [1, 2, 3], "optional": True}}},
    {"action_type": "HOTKEY", "parameters": {"keys": {"type": list, "range": [["ctrl", "s", "enter"]]}}},
    {"action_type": "SCROLL", "parameters": {"dx": {"type": int}, "dy": {"type": int}}},
    {"action_type": "TYPING", "parameters": {"text": {"type": str}}},
    {"action_type": "WAIT"}, {"action_type": "DONE"}, {"action_type": "FAIL"},
]


def response(value, *, incoming=20, outgoing=5, cached=10, finish="stop"):
    usage = SimpleNamespace(prompt_tokens=incoming, completion_tokens=outgoing,
                            prompt_tokens_details=SimpleNamespace(cached_tokens=cached))
    return SimpleNamespace(id="fixture-response", usage=usage, choices=[SimpleNamespace(
        finish_reason=finish, message=SimpleNamespace(content=value if isinstance(value, str) else json.dumps(value)))])


class SDK:
    max_retries = 0

    def __init__(self, replies):
        self.replies, self.requests = list(replies), []
        self.chat = SimpleNamespace(completions=SimpleNamespace(create=self.create))

    def create(self, **request):
        self.requests.append(request)
        result = self.replies.pop(0)
        if isinstance(result, Exception):
            raise result
        return result


class Environment:
    def __init__(self, image):
        self.image, self.actions, self.observations = image, [], 0

    def observe(self):
        self.observations += 1
        return {"screenshot": self.image}

    def step(self, action):
        self.actions.append(action)
        return self.observe()


class RecordedClientTests(unittest.TestCase):
    def test_measured_usage_and_cache_counts_with_unknown_cache_preserved(self):
        with TemporaryDirectory() as root:
            client = host_module.RecordedClient(SDK([response({}), response({}, cached=None)]), Path(root) / "calls.jsonl")
            client.create(category="role:solver", model="fixture")
            self.assertEqual(client.usage, Usage(20, 5))
            self.assertEqual(client.cached_tokens, 10)
            client.create(category="role:critic", model="fixture")
            self.assertEqual(client.usage, Usage(40, 10))
            self.assertIsNone(client.cached_tokens)
            rows = [json.loads(row) for row in client.path.read_text().splitlines()]
            self.assertEqual([r["event"] for r in rows], ["request", "response", "request", "response"])
            self.assertEqual(rows[0]["id"], rows[1]["id"])
            self.assertIsNone(rows[-1]["cached_tokens"])

    def test_unknown_or_invalid_usage_never_retries_the_request(self):
        for reply in [response({}, incoming=None), response({}, incoming=-1), TimeoutError("fixture")]:
            with self.subTest(reply=reply), TemporaryDirectory() as root:
                sdk = SDK([reply])
                client = host_module.RecordedClient(sdk, Path(root) / "calls.jsonl")
                with self.assertRaises(host_module.ModelFailure) as failure:
                    client.create(category="role:solver", model="fixture")
                self.assertIsNone(failure.exception.usage.input_tokens)
                self.assertEqual(len(sdk.requests), 1)
                self.assertEqual(client.calls, 1)
                self.assertEqual(client.unknown, 1)

    def test_failed_response_log_preserves_measured_usage_without_retry(self):
        with TemporaryDirectory() as root:
            sdk = SDK([response({})])
            client = host_module.RecordedClient(sdk, Path(root) / "calls.jsonl")
            original = host_module.append

            def fail_response(path, value):
                if value["event"] == "response":
                    raise OSError("full disk")
                original(path, value)

            with patch.object(host_module, "append", fail_response):
                with self.assertRaises(host_module.ModelFailure) as failure:
                    client.create(category="role:solver", model="fixture")
            self.assertEqual(failure.exception.usage, Usage(20, 5))
            self.assertEqual(client.usage, Usage(20, 5))
            self.assertEqual(len(sdk.requests), 1)


class ActionTests(unittest.TestCase):
    def test_native_schema_allows_supported_types_and_rejects_ambiguous_effects(self):
        valid = [{"action_type": "CLICK", "x": 12, "y": 8, "num_clicks": 2},
                 {"action_type": "HOTKEY", "keys": ["ctrl", "s"]},
                 {"action_type": "SCROLL", "dx": 0, "dy": -3}, {"action_type": "WAIT"}]
        for action in valid:
            self.assertEqual(host_module.validate_action(action, ACTIONS, [64, 48]), action)
        invalid = [{"action_type": "DONE"}, {"action_type": "FAIL"},
                   {"action_type": "CLICK", "x": "12", "y": 8},
                   {"action_type": "CLICK", "x": 64, "y": 8},
                   {"action_type": "CLICK", "x": True, "y": 8},
                   {"action_type": "CLICK", "x": 12},
                   {"action_type": "CLICK", "x": float("nan"), "y": 8},
                   {"action_type": "CLICK", "num_clicks": 4},
                   {"action_type": "SCROLL", "dy": -3},
                   {"action_type": "HOTKEY", "keys": ["bad_key"]},
                   {"action_type": "WAIT", "code": "..."}]
        for action in invalid:
            with self.subTest(action=action), self.assertRaises(ValueError):
                host_module.validate_action(action, ACTIONS, [64, 48])


@unittest.skipUnless(util.find_spec("PIL"), "Install experimental Pillow for screenshot checks")
class GUIHostTests(unittest.TestCase):
    def setUp(self):
        from PIL import Image
        image = BytesIO()
        Image.new("RGB", (64, 48), "white").save(image, format="PNG")
        self.png = image.getvalue()
        self.temp = TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)

    def host(self, replies, protocol_guard=None, **config):
        self.sdk = SDK(replies)
        self.env = Environment(self.png)
        client = host_module.RecordedClient(self.sdk, self.root / "calls.jsonl")
        return host_module.GUIHost(self.env, {"id": "fixture", "instruction": "Save the document"},
            {"screenshot": self.png}, client, {"model": "fixture", "task_memory_enabled": False,
                "role_protocol_retries": 0, **config}, self.root, ACTIONS,
            protocol_guard=protocol_guard)

    @staticmethod
    def request(host, role, artifacts=None):
        return RoleRequest(role, host.observe(), artifacts or {}, "bundle", "fixture", 0, monotonic() + 30)

    def test_solver_claim_has_no_gui_action_and_critic_rejection_refreshes(self):
        host = self.host([response({"reason": "Saved state visible", "action": None, "complete": True}),
                          response({"accepted": False, "evidence": [], "missing": ["Save status unclear"]})])
        reply = host.invoke(self.request(host, "solver"))
        self.assertEqual(reply.revision, 0)
        self.assertEqual(host.revision, 1)
        self.assertTrue(host.claimed)
        self.assertFalse(self.env.actions)
        rejected = host.invoke(self.request(host, "critic"))
        self.assertFalse(rejected.accepted)
        self.assertFalse(host.claimed)
        self.assertEqual(host.revision, 2)
        self.assertTrue(host.signals["replan_requested"])
        self.assertEqual(self.env.observations, 2)

    def test_only_explicit_role_artifacts_are_sent_and_images_stay_current(self):
        host = self.host([response({"subgoal": "Save", "steps": ["Press Save"], "uncertainties": [],
                                   "expected_evidence": "Saved label"})])
        plan = Artifact("planner", 0, {"subgoal": "Selected plan"})
        host.invoke(self.request(host, "planner", {"plan": plan}))
        content = self.sdk.requests[0]["messages"][1]["content"]
        original = json.loads(content[0]["text"])
        payload = json.loads(content[1]["text"])
        self.assertEqual(payload["artifacts"], {"plan": asdict(plan)})
        self.assertEqual(original, {"original_task": "Save the document"})
        self.assertEqual(payload["observation"]["screen_size"], [64, 48])
        self.assertEqual(len(content), 3)
        self.assertEqual(self.sdk.requests[0]["reasoning_effort"], "low")

    def test_monitor_updates_later_step_condition_in_real_episode(self):
        host = self.host([
            response({"requirements": ["Save"], "completion_evidence": ["Saved label"]}),
            response({"subgoal": "Save", "steps": ["Press Save"], "uncertainties": [], "expected_evidence": "Saved label"}),
            response({"reason": "Open menu", "action": {"action_type": "CLICK", "x": 12, "y": 8}, "complete": False}),
            response({"assessment": "Needs a new plan", "evidence": ["Dialog changed"], "signals": {"replan_requested": True}}),
            response({"subgoal": "Confirm", "steps": ["Confirm Save"], "uncertainties": [], "expected_evidence": "Saved label"}),
            response({"reason": "Wait for save", "action": {"action_type": "WAIT"}, "complete": False}),
        ])
        episode = Episode(host)
        episode.dispatch("start")
        segment = episode.dispatch("step")
        self.assertEqual(segment.roles, ("monitor", "planner", "solver"))
        self.assertEqual(episode.usage, Usage(120, 30))
        self.assertEqual(host.steps, 2)
        self.assertEqual(len(self.env.actions), 2)
        monitor_images = self.sdk.requests[3]["messages"][1]["content"]
        self.assertEqual(len(monitor_images), 4)
        self.assertEqual(self.sdk.requests[1]["messages"][1]["content"][0],
                         self.sdk.requests[4]["messages"][1]["content"][0])

    def test_bad_role_output_and_truncation_preserve_usage_and_have_no_action(self):
        outputs = [("converter", response({})), ("planner", response({})),
                   ("critic", response({"accepted": True, "evidence": [], "missing": []})),
                   ("solver", response({"reason": "done", "complete": True})),
                   ("solver", response('{"complete": false', finish="length")),
                   ("solver", response('{"complete":false,"complete":true}'))]
        for role, output in outputs:
            with self.subTest(role=role):
                host = self.host([output])
                with self.assertRaises(host_module.ModelFailure) as failure:
                    host.invoke(self.request(host, role))
                self.assertEqual(failure.exception.usage, Usage(20, 5))
                self.assertFalse(self.env.actions)

    def test_duplicate_presentation_fields_are_merged_and_extras_projected(self):
        raw = ('{"accepted":true,"evidence":["setting visible"],"missing":[],'
               '"requirements":["irrelevant extra"],"evidence":["saved state visible"],"missing":[]}')
        host = self.host([response(raw)])
        reply = host.invoke(self.request(host, "critic"))
        self.assertTrue(reply.accepted)
        self.assertEqual(reply.value, {"accepted": True,
            "evidence": ["setting visible", "saved state visible"], "missing": []})

    def test_one_external_guard_rewrite_is_used_before_any_action(self):
        corrected = '{"reason":"wait safely","action":{"action_type":"WAIT"},"complete":false}'
        maintenance_sdk = SDK([response(corrected, incoming=100, outgoing=20)])
        maintenance = host_module.RecordedClient(maintenance_sdk, self.root / "maintenance.jsonl")
        guard = ProtocolGuard(maintenance, {"model": "fixture"})
        original = '{"reason":"","action":{"action_type":"WAIT"},"complete":false}'
        host = self.host([response(original)], protocol_guard=guard)
        reply = host.invoke(self.request(host, "solver"))
        self.assertEqual(maintenance.calls, 1)
        self.assertEqual(reply.usage, Usage(20, 5))
        self.assertEqual(self.env.actions, [{"action_type": "WAIT"}])
        repair = json.loads((self.root / "protocol-guard.jsonl").read_text())
        self.assertEqual(repair["role"], "solver")
        self.assertIn("corrected", repair)

    def test_failed_external_guard_is_bounded_and_executes_no_action(self):
        class Guard:
            def __init__(self): self.calls = 0
            def repair(self, *args, **kwargs):
                self.calls += 1
                raise ValueError("still malformed")
        guard = Guard()
        host = self.host([response('{}')], protocol_guard=guard)
        with self.assertRaisesRegex(host_module.ModelFailure, "role_protocol_exhausted"):
            host.invoke(self.request(host, "solver"))
        self.assertEqual(guard.calls, 1)
        self.assertFalse(self.env.actions)
        repair = json.loads((self.root / "protocol-guard.jsonl").read_text())
        self.assertIsNone(repair["corrected"])

    def test_rejected_repair_retains_text_without_gui_effect_or_mixing_usage(self):
        corrected = '{"reason":"save","action":{"action_type":"HOTKEY","key":["ctrl","s"]},"complete":false}'
        maintenance_sdk = SDK([response(corrected, incoming=100, outgoing=20)])
        maintenance = host_module.RecordedClient(maintenance_sdk, self.root / "maintenance.jsonl")
        guard = ProtocolGuard(maintenance, {"model": "fixture"})
        original = '{"reason":"","action":{"action_type":"HOTKEY","keys":["ctrl","s"]},"complete":false}'
        host = self.host([response(original)], protocol_guard=guard)
        with self.assertRaisesRegex(host_module.ModelFailure, "protocol_guard_exhausted") as failure:
            host.invoke(self.request(host, "solver"))
        self.assertEqual(failure.exception.usage, Usage(20, 5))
        self.assertEqual(host.client.usage, Usage(20, 5))
        self.assertEqual(maintenance.usage, Usage(100, 20))
        self.assertEqual(host.client.calls, 1)
        self.assertEqual(maintenance.calls, 1)
        self.assertEqual(guard.interventions, 0)
        self.assertEqual(self.env.actions, [])
        self.assertEqual(self.env.observations, 0)
        self.assertEqual(host.revision, 0)
        repair = json.loads((self.root / "protocol-guard.jsonl").read_text())
        self.assertEqual(repair["original"], original)
        self.assertEqual(repair["corrected"], corrected)
        self.assertEqual(repair["repair_error"], "ProtocolRepairError:Unexpected action parameters")
        # Both requests carry the same upstream-derived schema; neither changes the validator.
        specification = host_module.canonical(host_module.action_specification(ACTIONS))
        self.assertIn(specification, self.sdk.requests[0]["messages"][0]["content"])
        self.assertIn(specification, maintenance_sdk.requests[0]["messages"][0]["content"])

    def test_eligibility_rejection_preserves_guard_slot_for_method_recheck(self):
        valid = {"reason": "save", "action": {"action_type": "HOTKEY", "keys": ["ctrl", "s"]},
                 "complete": False}
        maintenance = host_module.RecordedClient(SDK([response(valid)]), self.root / "maintenance.jsonl")
        guard = ProtocolGuard(maintenance, {"model": "fixture"})
        host = self.host([response({}), response(dict(valid, reason=""))],
                         protocol_guard=guard, role_protocol_retries=1)
        host.invoke(self.request(host, "solver"))
        self.assertEqual(host.client.calls, 2)
        self.assertEqual(maintenance.calls, 1)
        self.assertEqual(self.env.actions, [valid["action"]])

    def test_experience_conflict_comes_from_bound_transition(self):
        reply = {"assessment": "No bound experience is contradicted", "evidence": [],
                 "signals": {"experience_conflict": True}, "observations": []}
        host = self.host([response(reply)], task_memory_enabled=True)
        value = host.invoke(self.request(host, "monitor")).value
        self.assertFalse(value["signals"]["experience_conflict"])
        self.assertEqual(host.client.calls, 1)
        self.assertEqual(self.env.actions, [])

    def test_incomplete_png_is_rejected_and_step_limit_never_executes_extra_action(self):
        host = self.host([response({"reason": "Wait", "action": {"action_type": "WAIT"}, "complete": False})], max_steps=0)
        with self.assertRaisesRegex(host_module.ModelFailure, "step_limit") as failure:
            host.invoke(self.request(host, "solver"))
        self.assertEqual(failure.exception.usage, Usage(20, 5))
        self.assertFalse(self.env.actions)
        for raw in (self.png[:8], self.png[:32], self.png[:-12]):
            with self.subTest(length=len(raw)), self.assertRaises(ValueError):
                host._capture({"screenshot": raw})


if __name__ == "__main__":
    unittest.main()
