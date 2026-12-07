"""Full experience/role boundary checks using synthetic screens and queued replies.

These exercise the real host and Episode, with no model service or desktop VM.
"""
from dataclasses import replace
from io import BytesIO
from importlib.util import find_spec
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from time import monotonic
import unittest

from hld_gui import Episode, RoleRequest, Usage
from test_gui_host import ACTIONS, SDK, Environment, response, host_module, ProtocolGuard


def plan(reviews=None):
    return dict(subgoal="Find the setting", steps=["Focus the relevant panel"],
                uncertainties=[], expected_evidence="Setting visible", memory_review=reviews or [])


def decision(mid="M1", kind="different_route", evidence=None):
    return dict(id=mid, decision=kind, reason="Scrolling failed; focus the panel",
                new_evidence=evidence or [])


def monitor(tid, outcome="no_progress", signals=None):
    return dict(assessment="Compare the observed panel", evidence=["Panel before and after"],
                signals=signals or {}, observations=[dict(transition_id=tid, outcome=outcome,
                    condition="Setting outside the panel", lesson="Observed " + outcome,
                    next_probe="Focus the panel and inspect its scrollbar")])


def action(kind="SCROLL"):
    return dict(reason="Inspect the panel", complete=False,
                action={"action_type": "SCROLL", "dx": 0, "dy": -3} if kind == "SCROLL" else
                       {"action_type": "CLICK", "x": 12, "y": 8})


@unittest.skipUnless(find_spec("PIL"), "Install experimental Pillow for screenshot checks")
class ExperienceHostTests(unittest.TestCase):
    def setUp(self):
        from PIL import Image
        self.screens = []
        for color in ("white", "blue"):
            stream = BytesIO()
            Image.new("RGB", (64, 48), color).save(stream, "PNG")
            self.screens.append(stream.getvalue())
        self.temp = TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)

    def host(self, replies, *, guard=None, env=None, **config):
        self.sdk = SDK(replies)
        self.env = env or Environment(self.screens[0])
        self.client = host_module.RecordedClient(self.sdk, self.root / "method.jsonl")
        return host_module.GUIHost(self.env, dict(id="task", instruction="Find the setting"),
            dict(screenshot=self.screens[0]), self.client, dict(model="fixture", **config),
            self.root, ACTIONS, protocol_guard=guard)

    def request(self, host, role):
        return RoleRequest(role, host.observe(), {}, "bundle", "fixture", 0, monotonic() + 30)

    def invoke(self, host, role):
        return host.invoke(self.request(host, role))

    def rows(self, name):
        path = self.root / name
        return [json.loads(row) for row in path.read_text(encoding="utf-8").splitlines()] if path.exists() else []

    def payload(self, index):
        return json.loads(self.sdk.requests[index]["messages"][1]["content"][1]["text"])

    def test_five_role_episode_closes_memory_loop_without_extra_model_calls(self):
        screens = self.screens
        class ChangingEnvironment(Environment):
            def step(self, value):
                if self.actions:
                    self.image = screens[1]
                return super().step(value)
        host = self.host([
            response(dict(requirements=["Find setting"], completion_evidence=["Setting visible"])),
            response(plan()), response(action()), response(monitor("T1")),
            response(plan([decision()])), response(action("CLICK")),
            response(monitor("T2", "progress")),
            response(dict(reason="Setting visible", action=None, complete=True)),
            response(dict(accepted=True, evidence=["Setting visible"], missing=[])),
        ], env=ChangingEnvironment(screens[0]))
        episode = Episode(host)
        self.assertEqual(episode.dispatch("start").roles, ("converter", "planner", "solver"))
        self.assertEqual(episode.dispatch().roles, ("monitor", "planner", "solver"))
        self.assertEqual(episode.dispatch().roles, ("monitor", "solver"))
        self.assertTrue(episode.dispatch().accepted)
        self.assertTrue(episode.closed)
        self.assertEqual(episode.usage, Usage(180, 45))
        self.assertEqual((episode.calls, self.client.calls, len(self.sdk.requests)), (9, 9, 9))
        self.assertEqual(len(self.env.actions), 2)
        self.assertEqual(self.payload(4)["experience"]["records"][0]["id"], "M1")
        self.assertEqual(self.payload(5)["experience"]["route"]["memory_use"][0]["decision"], "different_route")
        events = self.rows("experience.jsonl")
        t2 = [e["transition"] for e in events if e["event"] == "memory_action_bound"][-1]
        self.assertEqual(t2["memory_use"][0]["id"], "M1")
        self.assertNotEqual(t2["before_sha256"], t2["after_sha256"])
        records = host.memory.context("setting", host.revision)["records"]
        m1 = next(r for r in records if r["id"] == "M1")
        self.assertEqual((m1["uses"], m1["successes"], m1["failures"]), (1, 1, 0))
        self.assertTrue(all(e["causal_benefit_proven"] is False for e in events
                            if e["event"] == "memory_action_reviewed"))
        self.assertFalse(host.signals["replan_requested"])
        self.assertEqual(len(self.rows("responses.jsonl")), 9)

    def test_contradiction_drives_graph_signal_and_next_review_resets_it(self):
        host = self.host([response(action()), response(monitor("T1")), response(plan([decision()])),
                          response(action("CLICK")), response(monitor("T2", "contradicted")),
                          response(action("CLICK")), response(monitor("T3", "unknown"))])
        for role in ("solver", "monitor", "planner", "solver"):
            self.invoke(host, role)
        reply = self.invoke(host, "monitor")
        self.assertTrue(reply.signals["experience_conflict"])
        self.assertTrue(reply.signals["replan_requested"])
        self.assertEqual(reply.signals, reply.value["signals"])
        self.invoke(host, "solver")
        reply = self.invoke(host, "monitor")
        self.assertFalse(reply.signals["experience_conflict"])
        self.assertFalse(reply.signals["replan_requested"])
        m1 = next(r for r in host.memory.context("setting", host.revision)["records"] if r["id"] == "M1")
        self.assertEqual((m1["failures"], m1["unknowns"]), (1, 1))

    def test_bad_reference_recheck_does_not_commit_partial_experience(self):
        host = self.host([response(action()), response(monitor("T999")), response(monitor("T1"))])
        self.invoke(host, "solver")
        reply = self.invoke(host, "monitor")
        self.assertEqual(reply.usage, Usage(40, 10))
        self.assertEqual(len(self.env.actions), 1)
        admitted = [e for e in self.rows("experience.jsonl") if e["event"] == "memory_admitted"]
        self.assertEqual(len(admitted), 1)
        self.assertEqual(admitted[0]["record"]["id"], "M1")
        self.assertEqual(self.payload(1), self.payload(2))
        self.assertEqual(sum(r["usage"]["input_tokens"] for r in self.rows("responses.jsonl")), 60)

    def test_planner_cannot_cite_unshown_frame_or_retry_without_new_evidence(self):
        host = self.host([response(action()), response(monitor("T1")), response(action()),
                          response(plan([decision(evidence=["F1"])])),
                          response(plan([decision(kind="justified_retry", evidence=["F2"])]))],
                         role_protocol_retries=0)
        for role in ("solver", "monitor", "solver"):
            self.invoke(host, role)
        for _ in range(2):
            with self.assertRaises(host_module.ModelFailure):
                self.invoke(host, "planner")
        self.assertEqual(self.payload(3)["experience"]["visible_frames"], ["F2"])
        self.assertFalse([e for e in self.rows("experience.jsonl") if e["event"] == "memory_route_bound"])
        self.assertEqual(len(self.env.actions), 2)

    def test_missing_intent_uses_billed_method_recheck_not_maintenance(self):
        maintenance = host_module.RecordedClient(SDK([]), self.root / "maintenance.jsonl")
        guard = ProtocolGuard(maintenance, dict(model="fixture"))
        host = self.host([response("Inspect the panel."), response(action())], guard=guard)
        reply = self.invoke(host, "solver")
        self.assertEqual(reply.usage, Usage(40, 10))
        self.assertEqual(maintenance.calls, 0)
        self.assertEqual(self.client.calls, 2)
        self.assertEqual(len(self.env.actions), 1)
        self.assertEqual(self.payload(0), self.payload(1))
        self.assertEqual([r["usage"] for r in self.rows("responses.jsonl")],
                         [dict(input_tokens=20, output_tokens=5)] * 2)

    def test_method_recheck_respects_total_request_limit(self):
        host = self.host([response("Missing action")], max_calls=1)
        with self.assertRaisesRegex(host_module.ModelFailure, "api_call_limit") as failure:
            self.invoke(host, "solver")
        self.assertEqual(failure.exception.usage, Usage(20, 5))
        self.assertEqual(self.client.calls, 1)
        self.assertEqual(self.env.actions, [])

    def test_failed_guard_and_method_recheck_have_separate_bounded_accounting(self):
        malformed = {**action(), "reason": ""}
        # The guard may repair wording, but cannot change SCROLL into CLICK.
        maintenance = host_module.RecordedClient(SDK([response(action("CLICK"), incoming=100, outgoing=20)]),
                                                  self.root / "maintenance.jsonl")
        guard = ProtocolGuard(maintenance, dict(model="fixture"))
        host = self.host([response(malformed), response(action())], guard=guard)
        reply = self.invoke(host, "solver")
        self.assertEqual(reply.usage, Usage(40, 10))
        self.assertEqual(maintenance.usage, Usage(100, 20))
        self.assertEqual((self.client.calls, maintenance.calls), (2, 1))
        self.assertEqual(self.env.actions, [action()["action"]])
        repair = self.rows("protocol-guard.jsonl")[0]
        self.assertEqual(json.loads(repair["corrected"]), action("CLICK"))
        self.assertIn("changed decision content", repair["repair_error"])

    def test_truncated_decision_is_rechecked_by_method_before_any_effect(self):
        maintenance = host_module.RecordedClient(SDK([]), self.root / "maintenance.jsonl")
        guard = ProtocolGuard(maintenance, dict(model="fixture"))
        host = self.host([response(action(), finish="length"), response(action("CLICK"))], guard=guard)
        reply = self.invoke(host, "solver")
        self.assertEqual(reply.usage, Usage(40, 10))
        self.assertEqual(maintenance.calls, 0)
        self.assertEqual(self.env.actions, [action("CLICK")["action"]])

    def test_late_model_reply_is_accounted_without_executing(self):
        host = self.host([response(action())])
        request = self.request(host, "solver")
        from unittest.mock import patch
        with patch.object(host_module, "monotonic", side_effect=[request.deadline - 1,
                request.deadline - 1, request.deadline + 1, request.deadline + 1]):
            with self.assertRaisesRegex(host_module.ModelFailure, "task_deadline") as failure:
                host.invoke(request)
        self.assertEqual(failure.exception.usage, Usage(20, 5))
        self.assertEqual(self.client.calls, 1)
        self.assertEqual(self.env.actions, [])

    def test_unknown_provider_and_gui_effects_are_never_replayed(self):
        host = self.host([TimeoutError("provider completion unknown")])
        with self.assertRaisesRegex(host_module.ModelFailure, "model_transport"):
            self.invoke(host, "solver")
        self.assertEqual(self.client.calls, 1)
        self.assertEqual(self.env.actions, [])
        class UnknownEnvironment(Environment):
            def step(self, value):
                self.actions.append(value)
                raise RuntimeError("GUI command outcome failed or is unknown; no replay")
        host = self.host([response(action())], env=UnknownEnvironment(self.screens[0]))
        with self.assertRaisesRegex(RuntimeError, "unknown; no replay"):
            self.invoke(host, "solver")
        self.assertEqual((self.client.calls, len(self.env.actions)), (1, 1))
        self.assertEqual(host.steps, 0)
        self.assertEqual(self.rows("experience.jsonl"), [])
        self.assertEqual([r["event"] for r in self.rows("actions.jsonl")], ["intent"])

    def test_cross_task_and_stale_observation_rejected_before_model(self):
        host = self.host([])
        request = self.request(host, "planner")
        for observation in (replace(request.observation, task_id="another-task"),
                            replace(request.observation, task="Different task"),
                            replace(request.observation, data={}),
                            replace(request.observation, revision=1)):
            with self.assertRaises(host_module.ModelFailure):
                host.invoke(replace(request, observation=observation))
        self.assertEqual(self.client.calls, 0)
        self.assertEqual(self.env.actions, [])

    def test_memory_switch_removes_injection_without_changing_role_schedule(self):
        p = plan()
        del p["memory_review"]
        host = self.host([response(dict(requirements=["Setting"], completion_evidence=["Visible"])),
                          response(p), response(action())], task_memory_enabled=False)
        episode = Episode(host)
        self.assertEqual(episode.dispatch("start").roles, ("converter", "planner", "solver"))
        self.assertEqual(episode.calls, 3)
        self.assertFalse(self.payload(1)["experience"]["enabled"])
        self.assertEqual(self.payload(1)["experience"]["records"], [])
        self.assertNotIn("memory_review", self.sdk.requests[1]["messages"][0]["content"])
        self.assertEqual(self.rows("experience.jsonl"), [])
        another = self.host([])
        self.assertEqual(another.memory.context("setting", 0)["records"], [])

    def test_schema_mode_exposes_only_current_memory_references(self):
        host = self.host([response(action()), response(monitor("T1")), response(plan([decision()]))],
                         role_output_mode="json_schema")
        for role in ("solver", "monitor", "planner"):
            self.invoke(host, role)
        schema = self.sdk.requests[2]["response_format"]["json_schema"]["schema"]
        review = schema["properties"]["memory_review"]["items"]["properties"]
        self.assertEqual(review["id"]["enum"], ["M1"])
        self.assertEqual(review["new_evidence"]["items"]["enum"], ["F1"])
        transition = self.sdk.requests[1]["response_format"]["json_schema"]["schema"]
        self.assertEqual(transition["properties"]["observations"]["items"]["properties"]
                         ["transition_id"]["enum"], ["T1"])


if __name__ == "__main__":
    unittest.main()
