"""Task-local experience is tested with explicit, synthetic observed transitions."""
from copy import deepcopy
import hashlib
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "experiments"))
try:
    from task_memory import ACTION_REASON_LIMIT, TaskMemory
finally:
    sys.path.pop(0)


def frame(revision, *, content=None, task_id="task"):
    return dict(task_id=task_id, screenshot_sha256=hashlib.sha256(
        (str(revision) if content is None else content).encode()).hexdigest())


def judgment(tid, outcome="no_progress", lesson="Scrolling did not reveal the item"):
    return dict(transition_id=tid, outcome=outcome, condition="Dropdown remains outside the viewport",
                lesson=lesson, next_probe="Focus the panel and use the scrollbar")


def decision(mid, kind="apply", evidence=None):
    return dict(id=mid, decision=kind, reason="Use observed feedback to choose a different control",
                new_evidence=evidence or [])


class TaskMemoryTests(unittest.TestCase):
    def setUp(self):
        self.events = []
        self.memory = TaskMemory("task", sink=self.events.append)
        self.memory.observe(0, frame(0))

    def transition(self, memory=None, before=0, after=1, action=None):
        memory = memory or self.memory
        memory.observe(after, frame(after))
        return memory.record_transition(before, after, action or {"action_type": "SCROLL", "dy": 3},
                                        "Reveal the dropdown")

    def learn(self, memory=None, before=0, after=1, lesson=None):
        memory = memory or self.memory
        t = self.transition(memory, before, after)
        context = memory.context("scroll dropdown", after)
        observation = judgment(t["id"])
        if lesson:
            observation["lesson"] = lesson
        record = memory.admit([observation], visible_transition_ids=[x["id"] for x in context["pending_transitions"]], revision=after)[0]
        return record

    def test_failed_action_changes_route_and_later_result_reviews_its_use(self):
        record = self.learn()
        context = self.memory.context("scroll dropdown", 1)
        route = self.memory.review([decision(record["id"], "different_route")], [record["id"]], 1)
        transition = self.transition(before=1, after=2, action={"action_type": "CLICK", "x": 10, "y": 20})
        self.assertEqual(transition["route_id"], route["id"])
        self.assertEqual(transition["memory_use"][0]["id"], record["id"])
        self.assertEqual(transition["before_revision"], 1)
        context = self.memory.context("dropdown", 2)
        self.assertEqual(context["visible_frames"], ["F1", "F2"])
        self.memory.admit([judgment(transition["id"], "progress", "The focused dropdown opened")],
                          visible_transition_ids=[transition["id"]], revision=2)
        records = self.memory.context("dropdown", 2)["records"]
        original = next(r for r in records if r["id"] == record["id"])
        self.assertEqual((original["uses"], original["successes"], original["failures"]), (1, 1, 0))
        self.assertEqual(original["source_transition"], "T1")
        events = [x["event"] for x in self.events]
        self.assertIn("memory_route_bound", events)
        self.assertIn("memory_action_bound", events)
        result = [x for x in self.events if x["event"] == "memory_action_reviewed"][-1]
        self.assertFalse(result["causal_benefit_proven"])
        self.assertEqual(result["source"], "monitor")

    def test_preview_and_mixed_invalid_admission_cannot_partially_commit(self):
        t = self.transition()
        self.memory.context("scroll", 1)
        before = deepcopy(self.events)
        result = self.memory.admit([judgment(t["id"])], visible_transition_ids=[t["id"]], revision=1, commit=False)
        self.assertEqual(result[0]["id"], "M1")
        self.assertEqual(self.events, before)
        self.assertEqual(self.memory.context("scroll", 1)["records"], [])
        with self.assertRaises(ValueError):
            self.memory.admit([judgment(t["id"]), judgment("T999")],
                              visible_transition_ids=[t["id"]], revision=1)
        self.assertEqual(self.events, before)
        self.assertEqual(self.memory.context("scroll", 1)["records"], [])
        admitted = self.memory.admit([judgment(t["id"])], visible_transition_ids=[t["id"]], revision=1)
        self.assertEqual(admitted[0]["id"], "M1")

    def test_review_preview_duplicate_unknown_or_missing_ids_never_changes_route(self):
        self.learn()
        self.memory.context("scroll", 1)
        before = deepcopy(self.events)
        route = self.memory.review([decision("M1")], ["M1"], 1, commit=False)
        self.assertEqual(route["id"], "R1")
        self.assertIsNone(self.memory.context("scroll", 1)["route"])
        for reviews in ([], [decision("M999")], [decision("M1"), decision("M1")]):
            with self.subTest(reviews=reviews), self.assertRaises(ValueError):
                self.memory.review(reviews, ["M1"], 1)
        self.assertEqual(self.events, before)
        self.assertEqual(self.memory.review([decision("M1")], ["M1"], 1)["id"], "R1")

    def test_retry_requires_a_new_changed_and_displayed_observation(self):
        self.learn()
        self.memory.context("scroll", 1)
        for evidence in ([], ["F1"], ["F999"]):
            with self.subTest(evidence=evidence), self.assertRaises(ValueError):
                self.memory.review([decision("M1", "justified_retry", evidence)], ["M1"], 1)
        self.memory.observe(2, frame(2, content="1"))
        self.memory.context("scroll", 2)
        with self.assertRaises(ValueError):
            self.memory.review([decision("M1", "justified_retry", ["F2"])], ["M1"], 2)
        self.memory.observe(3, frame(3))
        self.memory.context("scroll", 3)
        route = self.memory.review([decision("M1", "justified_retry", ["F3"])], ["M1"], 3)
        self.assertEqual(route["memory_use"][0]["new_evidence"], ["F3"])

    def test_retry_eligibility_is_explicit_and_uses_actual_displayed_hashes(self):
        self.learn()
        at_outcome = self.memory.context("scroll", 1, visible_frame_ids=["F1"])["records"][0]
        self.assertEqual(at_outcome["retry_eligible_frames"], [])
        self.assertNotIn("justified_retry", at_outcome["allowed_decisions"])
        self.assertIn("different_route", at_outcome["allowed_decisions"])
        # New revision numbers alone do not establish changed visual evidence.
        self.memory.observe(2, frame(2, content="1"))
        unchanged = self.memory.context("scroll", 2, visible_frame_ids=["F2"])["records"][0]
        self.assertEqual(unchanged["retry_eligible_frames"], [])
        self.memory.observe(3, frame(3))
        changed = self.memory.context("scroll", 3, visible_frame_ids=["F3"])["records"][0]
        self.assertEqual(changed["retry_eligible_frames"], ["F3"])
        self.assertIn("justified_retry", changed["allowed_decisions"])
        self.assertNotIn("retry_eligible_frames", self.memory._items["M1"])
        changed["retry_eligible_frames"].append("F999")
        self.assertEqual(self.memory.context("scroll", 3)["records"][0]["retry_eligible_frames"], ["F3"])

    def test_visible_frames_and_validator_exposure_remain_identical(self):
        self.learn()
        self.transition(before=1, after=2)
        context = self.memory.context("scroll", 2, visible_frame_ids=["F2"])
        self.assertEqual(context["visible_frames"], ["F2"])
        self.assertEqual(context["pending_transitions"], [])
        # A stored older frame is not evidence if this role never received it.
        with self.assertRaisesRegex(ValueError, "undisplayed frame"):
            self.memory.review([decision("M1", evidence=["F1"])], ["M1"], 2)
        self.assertEqual(self.memory.context("scroll", 2)["visible_frames"], ["F1", "F2"])
        for frames in ([], ["F0"], ["F999"], ["F2", "F2"]):
            with self.subTest(frames=frames), self.assertRaises(ValueError):
                self.memory.context("scroll", 2, visible_frame_ids=frames)

    def test_same_outcome_retry_error_explains_alternative_without_mutating_decision(self):
        # Frozen batch seven times mislabeled an alternative route as a retry
        # and described the memory's own outcome frame as newer than itself.
        self.learn()
        self.memory.context("scroll", 1, visible_frame_ids=["F1"])
        value = decision("M1", "justified_retry", ["F1"])
        original = deepcopy(value)
        before = deepcopy(self.events)
        with self.assertRaisesRegex(ValueError, "M1.*retry_eligible_frames=\\[\\].*different_route"):
            self.memory.review([value], ["M1"], 1)
        self.assertEqual(value, original)
        self.assertEqual(self.events, before)
        self.assertIsNone(self.memory.context("scroll", 1)["route"])
        # Only a new explicit method decision chooses the alternative route.
        route = self.memory.review([decision("M1", "different_route", ["F1"])], ["M1"], 1)
        self.assertEqual(route["memory_use"][0]["decision"], "different_route")
        self.assertEqual(route["id"], "R1")

    def test_role_diagnostic_reason_cannot_fail_after_acknowledged_action(self):
        self.memory.observe(1, frame(1))
        reason = "Observed diagnostic detail. " * 40
        transition = self.memory.record_transition(0, 1, {"action_type": "WAIT"}, reason)
        self.assertEqual(transition["reason"], reason.strip())
        self.memory.observe(2, frame(2))
        with self.assertRaisesRegex(ValueError, "action reason"):
            self.memory.record_transition(1, 2, {"action_type": "WAIT"}, "x" * (ACTION_REASON_LIMIT + 1))

    def test_old_unreviewed_or_already_reviewed_transition_cannot_use_current_screenshot(self):
        transition = self.transition()
        self.memory.context("scroll", 1)
        self.memory.observe(2, frame(2))
        context = self.memory.context("scroll", 2)
        self.assertEqual(context["pending_transitions"], [])
        with self.assertRaises(ValueError):
            self.memory.admit([judgment(transition["id"])], visible_transition_ids=[], revision=2)
        t2 = self.transition(before=2, after=3)
        self.memory.context("scroll", 3)
        self.memory.admit([judgment(t2["id"])], visible_transition_ids=[t2["id"]], revision=3)
        self.memory.context("scroll", 3)
        with self.assertRaises(ValueError):
            self.memory.admit([judgment(t2["id"])], visible_transition_ids=[t2["id"]], revision=3)

    def test_observed_transition_and_task_identity_are_required(self):
        with self.assertRaises(ValueError):
            self.memory.record_transition(0, 1, {"action_type": "WAIT"}, "Wait")
        with self.assertRaises(ValueError):
            self.memory.observe(1, frame(1, task_id="another-task"))
        self.transition()
        with self.assertRaises(ValueError):
            self.memory.record_transition(0, 1, {"action_type": "WAIT"}, "Wait")
        with self.assertRaises(ValueError):
            self.memory.observe(1, frame(1, content="different"))
        other = TaskMemory("another-task")
        other.observe(0, frame(0, task_id="another-task"))
        self.assertEqual(other.context("scroll", 0)["records"], [])

    def test_active_route_is_pinned_and_capacity_is_bounded(self):
        memory = TaskMemory("task", max_items=2, recall_limit=1)
        memory.observe(0, frame(0))
        self.learn(memory, lesson="Protect this first lesson")
        memory.context("first lesson", 1)
        memory.review([decision("M1")], ["M1"], 1)
        self.learn(memory, before=1, after=2, lesson="A newer irrelevant lesson")
        self.assertEqual(memory.context("newer irrelevant", 2, prefer_active=True)["records"][0]["id"], "M1")
        self.learn(memory, before=2, after=3, lesson="A third lesson")
        self.assertEqual(len(memory._items), 2)
        self.assertIn("M1", memory._items)
        self.assertNotIn("M2", memory._items)

    def test_new_failure_enters_full_planner_recall_without_losing_solver_bindings(self):
        for review_before_admission in (False, True):
            with self.subTest(review_before_admission=review_before_admission):
                memory = TaskMemory("task")
                memory.observe(0, frame(0))
                for revision in range(1, 5):
                    self.learn(memory, before=revision - 1, after=revision,
                               lesson=f"Earlier scroll lesson {revision}")
                old_ids = [x["id"] for x in memory.context("scroll", 4)["records"]]
                self.assertEqual(len(old_ids), 4)
                memory.review([decision(mid) for mid in old_ids], old_ids, 4)
                failed = self.transition(memory, before=4, after=5)
                memory.context("scroll", 5)
                if review_before_admission:
                    # Feedback can arrive after a same-revision route review.
                    memory.review([decision(mid) for mid in old_ids], old_ids, 5)
                memory.admit([judgment(failed["id"], "contradicted", "Use a different panel")],
                             visible_transition_ids=[failed["id"]], revision=5)
                planner = memory.context("scroll", 5)
                planner_ids = [x["id"] for x in planner["records"]]
                self.assertEqual(len(planner_ids), 4)
                self.assertIn("M5", planner_ids)
                solver = memory.context("different panel", 5, prefer_active=True)
                self.assertEqual({x["id"] for x in solver["records"]}, set(old_ids))
                self.assertEqual({x["id"] for x in solver["route"]["memory_use"]}, set(old_ids))
                memory.context("scroll", 5)
                route = memory.review([decision(mid, "different_route") for mid in planner_ids], planner_ids, 5)
                solver = memory.context("Earlier scroll", 5, prefer_active=True)
                self.assertEqual({x["id"] for x in solver["records"]}, set(planner_ids))
                action = self.transition(memory, before=5, after=6,
                                         action={"action_type": "CLICK", "x": 20, "y": 40})
                self.assertEqual(action["route_id"], route["id"])
                self.assertEqual({x["id"] for x in action["memory_use"]}, set(planner_ids))
                memory.context("panel", 6)
                memory.admit([judgment(action["id"], "progress", "The alternative panel opened")],
                             visible_transition_ids=[action["id"]], revision=6)
                retained = memory.context("panel", 6, prefer_active=True)["records"]
                new_experience = next(x for x in retained if x["id"] == "M5")
                self.assertEqual((new_experience["uses"], new_experience["successes"]), (1, 1))

    def test_capacity_saturation_preserves_bound_memory_and_records_feedback(self):
        memory = TaskMemory("task", max_items=1, recall_limit=1)
        memory.observe(0, frame(0))
        self.learn(memory)
        memory.context("scroll", 1)
        memory.review([decision("M1")], ["M1"], 1)
        transition = self.transition(memory, before=1, after=2)
        memory.context("scroll", 2)
        self.assertEqual(memory.admit([judgment(transition["id"], "progress", "Changed condition succeeded")],
            visible_transition_ids=[transition["id"]], revision=2), [])
        record = memory.context("scroll", 2)["records"][0]
        self.assertEqual((record["uses"], record["successes"]), (1, 1))

    def test_external_mutation_cannot_rewrite_source_or_bound_experience(self):
        self.learn()
        context = self.memory.context("scroll", 1)
        context["records"][0]["lesson"] = "fabricated"
        route = self.memory.review([decision("M1")], ["M1"], 1)
        route["memory_use"][0]["id"] = "M999"
        self.assertNotEqual(self.memory.context("scroll", 1)["records"][0]["lesson"], "fabricated")
        transition = self.transition(before=1, after=2)
        self.assertEqual(transition["memory_use"][0]["id"], "M1")
        transition["action"]["action_type"] = "FAKE"
        self.assertEqual(self.memory.context("scroll", 2)["pending_transitions"][0]["action"]["action_type"], "SCROLL")

    def test_disabled_ablation_emits_no_experience_and_accepts_normal_actions(self):
        memory = TaskMemory("task", enabled=False, sink=self.events.append)
        memory.observe(0, frame(0))
        transition = self.transition(memory)
        context = memory.context("scroll", 1)
        self.assertEqual(context, dict(enabled=False, records=[], pending_transitions=[], visible_frames=[], route=None))
        self.assertEqual(memory.admit([], visible_transition_ids=[], revision=1), [])
        self.assertEqual(memory.review([], [], 1)["memory_use"], [])
        self.assertEqual(transition["memory_use"], [])
        self.assertEqual(self.events, [])

    def test_large_text_is_rejected_and_action_preview_is_explicitly_marked(self):
        transition = self.transition(action={"action_type": "TYPING", "text": "a" * 1000})
        self.memory.context("typing", 1)
        with self.assertRaises(ValueError):
            self.memory.admit([judgment(transition["id"], lesson="x" * 513)], visible_transition_ids=[transition["id"]], revision=1)
        self.assertEqual(transition["truncated_action_fields"], ["text"])
        self.assertEqual(len(transition["action"]["text"]), 240)
        self.assertEqual(len(transition["action_sha256"]), 64)
        self.assertEqual(self.memory.context("typing", 1)["records"], [])

    def test_unknown_result_is_explicit_and_never_counted_as_success_or_failure(self):
        self.learn()
        self.memory.context("scroll", 1)
        self.memory.review([decision("M1", "recheck")], ["M1"], 1)
        transition = self.transition(before=1, after=2)
        self.memory.context("scroll", 2)
        with self.assertRaises(ValueError):
            self.memory.admit([], visible_transition_ids=[transition["id"]], revision=2)
        admitted = self.memory.admit([judgment(transition["id"], "unknown", "The result is obscured by a dialog")],
                                    visible_transition_ids=[transition["id"]], revision=2)
        self.assertEqual(admitted[0]["outcome"], "unknown")
        original = next(r for r in self.memory.context("scroll", 2)["records"] if r["id"] == "M1")
        self.assertEqual((original["uses"], original["successes"], original["failures"], original["unknowns"]), (1, 0, 0, 1))


if __name__ == "__main__":
    unittest.main()
