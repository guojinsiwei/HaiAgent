from io import BytesIO
import unittest
from unittest.mock import Mock

from PIL import Image
from sage11 import Graph, Reply, Settings
from sage11.actions import Action
from sage11.runtime import Episode
from sage11.session import Halt


class ProposalFeedbackTests(unittest.TestCase):
    def run_episode(self, proposals, *, repaired=False):
        png = BytesIO()
        Image.new("RGB", (64, 64)).save(png, format="PNG")
        desktop = Mock(spec=["execute", "observe"])
        desktop.observe.return_value = png.getvalue()
        model = Mock(spec=["complete"])
        responses = [
            '{"obligations":["save"],"constraints":[]}', "inspect then save",
            *proposals, '{"progress":true,"replan":true,"evidence":"new dialog"}',
            "save the document", "pyautogui.hotkey('ctrl','s')",
        ]
        model.complete.side_effect = [Reply(text, 1, 1) for text in responses]
        episode = Episode("Save the edited document", desktop, model, Graph(), Settings(max_actions=2), None)
        episode.feedback = "The active document still needs saving."
        if repaired:
            episode.recovery = Mock()
            episode.recovery.repair.return_value = Action("press", {"key": "enter"})
        with self.assertRaises(Halt) as stopped:
            episode.execute()
        self.assertEqual(stopped.exception.status, "action_limit")
        self.assertEqual(desktop.execute.call_count, 2)
        calls = [c.args for c in model.complete.call_args_list]
        self.assertEqual([r for r, _, _ in calls[-2:]], ["planner", "solver"])
        for _, state, _ in calls[-2:]:
            self.assertEqual(state["feedback"], "The active document still needs saving.")
        return calls

    def test_retry_guidance_expires_after_valid_action_on_unchanged_pixels(self):
        for proposal, corrective in (
                ("unclear action", "one unambiguous"),
                ("\n".join(["pyautogui.press('tab')"] * 3), "whole sequence was withheld")):
            with self.subTest(proposal=proposal):
                calls = self.run_episode([proposal, '{"kind":"press","args":{"key":"enter"}}'])
                self.assertIn(corrective, calls[3][1]["feedback"])
                self.assertEqual(calls[2][2], calls[3][2])

    def test_successful_format_repair_preserves_the_existing_route_feedback(self):
        calls = self.run_episode(["unclear action"], repaired=True)
        self.assertEqual(sum(role == "solver" for role, *_ in calls), 2)
