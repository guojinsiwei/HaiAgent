from io import BytesIO
import unittest
from unittest.mock import Mock

from PIL import Image
from sage10 import Graph, Reply, Settings
from sage10.actions import Action
from sage10.runtime import Episode
from sage10.session import Halt


class DeliveryTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        stream = BytesIO()
        Image.new("RGB", (32, 32), "white").save(stream, format="PNG")
        cls.screen = stream.getvalue()

    def episode(self, responses, **settings):
        env, model = Mock(spec=["execute", "observe"]), Mock(spec=["complete"])
        env.observe.return_value = self.screen
        model.complete.side_effect = [Reply(text, 1, 1) for text in responses]
        return Episode("Edit and save the document", env, model, Graph(), Settings(**settings), None)

    def test_oversized_sequence_withholds_every_action_and_accepts_a_shorter_route(self):
        episode = self.episode(["pyautogui.press('tab')\npyautogui.press('enter')\npyautogui.hotkey('ctrl','s')",
                                "pyautogui.press('enter')\npyautogui.hotkey('ctrl','s')"], max_actions=50)
        episode.result.actions = 48
        episode.observe()
        self.assertEqual(episode.solve(), Action("press", {"key": "enter"}))
        self.assertEqual(list(episode.pending), [Action("hotkey", {"keys": ["ctrl", "s"]})])
        first, second = [c.args for c in episode.session.model.complete.call_args_list]
        self.assertEqual(first[2], second[2])
        self.assertEqual(second[1]["remaining_gui_actions"], 2)
        self.assertIn("whole sequence was withheld", second[1]["feedback"])
        self.assertNotIn("_single_action_retry", second[1])
        episode.env.execute.assert_not_called()

    def test_two_impossible_proposals_stop_without_dispatch_or_format_repair(self):
        episode = self.episode(["pyautogui.press('tab')\npyautogui.press('enter')"] * 2, max_actions=1)
        episode.recovery = Mock()
        episode.observe()
        with self.assertRaises(Halt) as stop:
            episode.solve()
        self.assertEqual(stop.exception.status, "unverified")
        self.assertFalse(episode.pending)
        self.assertEqual(episode.result.calls, 2)
        episode.recovery.repair.assert_not_called()
        episode.env.execute.assert_not_called()

    def test_call_limit_still_applies_to_shorter_proposal(self):
        episode = self.episode(["pyautogui.press('tab')\npyautogui.press('enter')"], max_actions=1, max_calls=1)
        episode.observe()
        with self.assertRaises(Halt) as stop:
            episode.solve()
        self.assertEqual(stop.exception.status, "call_limit")
        self.assertFalse(episode.pending)
        episode.env.execute.assert_not_called()

    def test_fourth_queued_click_on_unchanged_pixels_cancels_tail_and_observes(self):
        episode = self.episode(['{"obligations":["edit"],"constraints":[]}', "select a control",
                                "\n".join(["pyautogui.click(4,4)"] * 6),
                                '{"progress":false,"replan":true,"evidence":"unchanged after three clicks"}',
                                "use a different route", "pyautogui.press('enter')"],
                               max_actions=6, max_calls=6)
        with self.assertRaises(Halt) as stop:
            episode.execute()
        self.assertEqual(stop.exception.status, "call_limit")
        self.assertEqual([c.args[0].kind for c in episode.env.execute.call_args_list],
                         ["click", "click", "click", "press"])
        self.assertFalse(episode.pending)
        roles = [c.args[0] for c in episode.session.model.complete.call_args_list]
        self.assertEqual(roles, ["converter", "planner", "solver", "monitor", "planner", "solver"])

    def test_queued_repetition_requires_same_pixels_and_same_action(self):
        episode = self.episode([])
        episode.observe()
        old = Action("click", {"x": 4, "y": 4})
        episode.history.extend([(old, None, episode.frame_id)] * 3)
        self.assertFalse(episode.repeated(Action("click", {"x": 5, "y": 4}), queued=True))
        episode.frame_id = "different"
        self.assertFalse(episode.repeated(old, queued=True))

    def test_monitor_delivery_prompt_only_appears_near_the_limit(self):
        episode = self.episode([], max_actions=50)
        episode.observe()
        episode.result.actions = 39
        self.assertNotIn("delivery_check", episode.role_state("monitor", {}))
        episode.result.actions += 1
        state = episode.role_state("monitor", {})
        self.assertEqual(state["remaining_gui_actions"], 10)
        self.assertIn("replan", state["delivery_check"])
