"""Recorded v4 effective scheduling expressed in HLD's immutable Bundle format.

The v4 graph's Monitor->Planner recovery edge was implemented in its host.
These fixtures check the migrated scheduling contract, not old GUI behavior.
"""
import unittest

from hld_gui import Bundle, Episode, Paradigm, RoleReply, Step, Usage
from hld_gui.schema import validate_dependencies
from test_runtime_edges import Host


def frozen_v4_fixture():
    return Bundle((
        Paradigm("v4_frozen_start", "start", (
            Step("converter"),
            Step("planner", inputs=("contract",), fresh=("contract",)),
            Step("solver", inputs=("contract", "plan"), fresh=("plan",)),
        )),
        Paradigm("v4_frozen_step", "step", (
            Step("monitor", inputs=("contract", "plan", "action")),
            Step("planner", when={"replan_requested": True},
                 inputs=("contract", "plan", "assessment"), fresh=("assessment",)),
            Step("solver", inputs=("contract", "plan", "assessment"), fresh=("assessment",)),
        )),
        Paradigm("v4_frozen_review", "review", (Step("critic"),)),
    ))


class V4FrozenWorkflowTests(unittest.TestCase):
    def test_known_monitor_replanning_edge_is_preserved_for_both_old_paths(self):
        bundle = frozen_v4_fixture()
        validate_dependencies(bundle)
        for original_path in ("advance", "recover"):
            for replan in (False, True):
                with self.subTest(original_path=original_path, replan=replan):
                    host = Host()
                    episode = Episode(host, bundle)
                    self.assertEqual(episode.dispatch("start").roles,
                                     ("converter", "planner", "solver"))
                    # The current Monitor result replaces the preceding state.
                    host.signals["replan_requested"] = not replan
                    host.callback = lambda request: RoleReply(
                        {"observed": "current feedback"}, request.observation.revision,
                        Usage(3, 1), signals={"replan_requested": replan}
                    ) if request.role == "monitor" else None
                    segment = episode.dispatch("step")
                    expected = ("monitor", "planner", "solver") if replan else ("monitor", "solver")
                    self.assertEqual(segment.roles, expected)
                    self.assertEqual(segment.paradigm, "v4_frozen_step")
                    self.assertFalse(any(e.get("fallback") for e in episode.events if e["event"] == "selection"))

    def test_skipped_planner_reuses_marked_plan_with_current_assessment(self):
        host = Host()
        episode = Episode(host, frozen_v4_fixture())
        episode.dispatch("start")
        episode.dispatch("step")
        request = host.requests[-1]
        self.assertEqual(request.role, "solver")
        self.assertEqual(request.artifacts["plan"].revision, 0)
        self.assertEqual(request.artifacts["assessment"].revision, 1)
        self.assertEqual(request.observation.revision, 1)

    def test_completion_requires_independent_critic_and_never_changes_bundle(self):
        bundle = frozen_v4_fixture()
        identity = bundle.identity
        host = Host()
        episode = Episode(host, bundle)
        episode.dispatch("start")
        for _ in range(3):
            episode.dispatch("step")
            self.assertEqual(episode.bundle.identity, identity)
        host.signals["completion_claimed"] = True
        segment = episode.dispatch("step")
        self.assertEqual(segment.roles, ("critic",))
        self.assertTrue(segment.accepted)
        self.assertTrue(episode.closed)
        self.assertEqual(episode.bundle.identity, identity)
        self.assertEqual(set(r.role for r in host.requests),
                         {"converter", "planner", "solver", "monitor", "critic"})


if __name__ == "__main__":
    unittest.main()
