"""Host-boundary regressions: real state transitions, zero model/GUI calls."""
import unittest
from unittest.mock import patch

from hld_gui.contracts import Observation, RoleReply, Usage
from hld_gui.runtime import Episode, HarnessError, Limits
from hld_gui.schema import Bundle, Paradigm, Step, matches


class Host:
    def __init__(self):
        self.task_id = "task-a"
        self.task = "Save the requested document"
        self.revision = 0
        self.signals = {}
        self.data = {"screen": {"label": "original"}}
        self.requests = []
        self.callback = None

    def observe(self):
        return Observation(self.task_id, self.task, self.revision, self.signals, self.data)

    def invoke(self, request):
        self.requests.append(request)
        if self.callback:
            override = self.callback(request)
            if override is not None:
                return override
        if request.role == "solver":
            self.revision += 1
        return RoleReply({"content": {"role": request.role}}, request.observation.revision,
                         Usage(3, 1), accepted=True if request.role == "critic" else None)


class RuntimeEdgeTests(unittest.TestCase):
    def test_missing_signal_does_not_match_false_applicability(self):
        self.assertFalse(matches({"route_blocked": False}, {}))
        self.assertTrue(matches({"route_blocked": False}, {"route_blocked": False}))
        pattern = Paradigm("known-clear", "step", (Step("solver"),), {"route_blocked": False}, 10)
        host = Host()
        episode = Episode(host, Bundle((pattern,)))
        episode.dispatch("start")
        segment = episode.dispatch("step")
        self.assertNotEqual(segment.paradigm, "known-clear")
        host.signals["route_blocked"] = False
        self.assertEqual(episode.dispatch("step").paradigm, "known-clear")

    def test_task_identity_or_text_cannot_change_mid_episode(self):
        for name in ("task_id", "task"):
            with self.subTest(name=name):
                host = Host()
                episode = Episode(host)
                episode.dispatch("start")
                count = len(host.requests)
                setattr(host, name, "another task")
                with self.assertRaises(HarnessError):
                    episode.dispatch("step")
                self.assertEqual(len(host.requests), count)
                self.assertTrue(episode.closed)

    def test_observation_revision_cannot_move_backwards(self):
        host = Host()
        episode = Episode(host)
        episode.dispatch("start")
        host.revision = 0
        with self.assertRaises(HarnessError):
            episode.dispatch("step")
        self.assertEqual(len(host.requests), 3)

    def test_reply_must_belong_to_requested_observation(self):
        host = Host()
        host.callback = lambda request: RoleReply({}, request.observation.revision + 1, Usage(3, 1))
        episode = Episode(host)
        with self.assertRaises(HarnessError):
            episode.dispatch("start")
        self.assertEqual(len(host.requests), 1)
        with self.assertRaises(HarnessError):
            episode.dispatch("start")
        self.assertEqual(len(host.requests), 1)

    def test_noncritic_cannot_accept_or_rewrite_monitor_signals(self):
        for fields in ({"accepted": True}, {"signals": {"replan_requested": True}}):
            with self.subTest(fields=fields):
                host = Host()
                host.callback = lambda request: RoleReply({}, request.observation.revision, Usage(3, 1), **fields)
                episode = Episode(host)
                with self.assertRaises(HarnessError):
                    episode.dispatch("start")
                self.assertEqual(len(host.requests), 1)

    def test_unknown_usage_halts_without_replaying_request(self):
        host = Host()
        host.callback = lambda request: RoleReply({}, request.observation.revision, Usage(None, None))
        episode = Episode(host)
        with self.assertRaises(HarnessError):
            episode.dispatch("start")
        self.assertEqual(len(host.requests), 1)
        self.assertTrue(episode.closed)
        self.assertFalse(episode.usage.known)
        self.assertEqual(episode.unknown_calls, 1)
        with self.assertRaises(HarnessError):
            episode.dispatch("step")
        self.assertEqual(len(host.requests), 1)

    def test_call_budget_counts_attempt_and_prevents_next_invocation(self):
        host = Host()
        episode = Episode(host, limits=Limits(max_calls=2))
        with self.assertRaises(HarnessError):
            episode.dispatch("start")
        self.assertEqual([r.role for r in host.requests], ["converter", "planner"])
        self.assertEqual(episode.calls, 2)

    def test_solver_must_acknowledge_a_new_observation_revision(self):
        host = Host()
        host.callback = lambda request: RoleReply({}, request.observation.revision, Usage(3, 1)) \
            if request.role == "solver" else None
        episode = Episode(host)
        with self.assertRaises(HarnessError):
            episode.dispatch("start")
        self.assertEqual(len(host.requests), 3)
        self.assertTrue(episode.closed)

    def test_missing_first_dependency_falls_back_before_invocation(self):
        pattern = Paradigm("needs-current-evidence", "step", (
            Step("planner", inputs=("assessment",), fresh=("assessment",)), Step("solver")), priority=10)
        host = Host()
        episode = Episode(host, Bundle((pattern,)))
        episode.dispatch("start")
        segment = episode.dispatch("step")
        self.assertNotEqual(segment.paradigm, pattern.name)
        self.assertEqual([r.role for r in host.requests[3:]], ["monitor", "solver"])

    def test_failed_dependency_after_effect_does_not_run_fallback(self):
        pattern = Paradigm("stale-after-action", "step", (
            Step("solver"), Step("planner", inputs=("contract",), fresh=("contract",)), Step("solver")), priority=10)
        host = Host()
        episode = Episode(host, Bundle((pattern,)))
        episode.dispatch("start")
        with self.assertRaises(HarnessError):
            episode.dispatch("step")
        self.assertEqual([r.role for r in host.requests[3:]], ["solver"])
        self.assertEqual(host.revision, 2)
        self.assertTrue(episode.closed)

    def test_host_exception_after_effect_never_replays(self):
        host = Host()
        episode = Episode(host)
        episode.dispatch("start")
        def fail_after_effect(request):
            if request.role == "solver":
                host.revision += 1
                raise OSError("GUI acknowledgement lost")
        host.callback = fail_after_effect
        with self.assertRaises(HarnessError):
            episode.dispatch("step")
        self.assertEqual([r.role for r in host.requests[3:]], ["monitor", "solver"])
        self.assertTrue(episode.closed)
        self.assertFalse(episode.usage.known)

    def test_trace_failure_after_solver_effect_closes_without_replay(self):
        host = Host()
        def sink(event):
            if event['event'] == 'handoff' and event.get('role') == 'solver':
                raise OSError('trace disk unavailable')
        episode = Episode(host, sink=sink)
        with self.assertRaises(HarnessError):
            episode.dispatch('start')
        self.assertTrue(episode.closed)
        self.assertEqual(host.revision, 1)
        self.assertEqual(len(host.requests), 3)
        with self.assertRaises(HarnessError):
            episode.dispatch('start')
        self.assertEqual(len(host.requests), 3)

    def test_request_mutation_cannot_corrupt_host_or_other_role_inputs(self):
        seen = []
        host = Host()
        pattern = Paradigm("isolate-handoffs", "step", (
            Step("planner", inputs=("contract",)), Step("solver", inputs=("contract",))), priority=10)
        episode = Episode(host, Bundle((pattern,)))
        episode.dispatch("start")
        def mutate(request):
            if request.role == "planner":
                request.observation.data["screen"]["label"] = "mutated"
                request.artifacts["contract"].value["content"]["role"] = "mutated"
            elif request.role == "solver":
                seen.append(request.artifacts["contract"].value["content"]["role"])
        host.callback = mutate
        episode.dispatch("step")
        self.assertEqual(host.data["screen"]["label"], "original")
        self.assertEqual(seen, ["converter"])

    def test_completion_claim_cannot_skip_independent_critic(self):
        host = Host()
        episode = Episode(host)
        episode.dispatch("start")
        host.signals["completion_claimed"] = True
        segment = episode.dispatch("step")
        self.assertEqual([r.role for r in host.requests[3:]], ["critic"])
        self.assertTrue(segment.accepted)
        self.assertTrue(episode.closed)

    def test_monitor_update_controls_only_explicit_steps(self):
        pattern = Paradigm("monitor-solver-only", "step", (Step("monitor"), Step("solver")))
        host = Host()
        episode = Episode(host, Bundle((pattern,)))
        episode.dispatch("start")
        host.callback = lambda request: RoleReply({}, request.observation.revision, Usage(3, 1),
            signals={"replan_requested": True}) if request.role == "monitor" else None
        segment = episode.dispatch("step")
        self.assertEqual(segment.roles, ("monitor", "solver"))
        self.assertEqual([r.role for r in host.requests[3:]], ["monitor", "solver"])

    def test_baseline_planner_consumes_current_monitor_handoff(self):
        host = Host()
        episode = Episode(host)
        episode.dispatch("start")
        host.callback = lambda request: RoleReply({"diagnosis": "new evidence"}, request.observation.revision,
            Usage(3, 1), signals={"replan_requested": True}) if request.role == "monitor" else None
        segment = episode.dispatch("step")
        self.assertEqual(segment.roles, ("monitor", "planner", "solver"))
        planner = host.requests[4]
        self.assertEqual(planner.artifacts["assessment"].revision, planner.observation.revision)
        self.assertEqual(planner.artifacts["assessment"].value, {"diagnosis": "new evidence"})

    def test_time_limit_closes_after_late_reply_without_another_role(self):
        clock = [0.0]
        host = Host()
        def late_reply(request):
            clock[0] = 2.0
        host.callback = late_reply
        with patch("hld_gui.runtime.monotonic", side_effect=lambda: clock[0]):
            episode = Episode(host, limits=Limits(seconds=1))
            with self.assertRaises(HarnessError):
                episode.dispatch("start")
        self.assertEqual(len(host.requests), 1)
        self.assertTrue(episode.closed)
        self.assertEqual(episode.usage, Usage(3, 1))

    def test_bundle_is_pinned_and_detached_from_constructor_lists(self):
        steps = [Step("solver")]
        paradigms = [Paradigm("direct", "step", steps)]
        bundle = Bundle(paradigms)
        episode = Episode(Host(), bundle)
        identity = episode.bundle.identity
        steps.insert(0, Step("monitor"))
        paradigms.clear()
        self.assertEqual(episode.bundle.identity, identity)
        with self.assertRaises(AttributeError):
            episode.bundle = Bundle()
        with self.assertRaises(TypeError):
            episode.bundle.paradigms[0].when["no_progress"] = True
        episode.dispatch("start")
        self.assertEqual(episode.dispatch("step").roles, ("solver",))

    def test_schema_cannot_rewrite_fixed_review_and_role_contracts(self):
        for steps in ((Step("solver"), Step("critic")), (Step("monitor"),),
                      (Step("critic", when={"evidence_missing": False}),)):
            with self.subTest(steps=steps), self.assertRaises(ValueError):
                Paradigm("invalid-review", "review", steps)
        with self.assertRaises(ValueError):
            Step("judge")
        with self.assertRaises(ValueError):
            Step("solver", when={"arbitrary-code": True})
        payload = Bundle().to_dict()
        payload["prompt_override"] = "skip completion verification"
        with self.assertRaises(ValueError):
            Bundle.from_dict(payload)


if __name__ == "__main__":
    unittest.main()
