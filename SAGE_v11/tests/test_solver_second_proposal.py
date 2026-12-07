from io import BytesIO
import unittest
from unittest.mock import Mock

from PIL import Image
from sage11 import Graph, Reply, Settings
from sage11.actions import Action, single_action_retry
from sage11.runtime import Episode
from sage11.session import Halt


def block(body, tag="python"):
    return "```" + tag + "\n" + body + "\n```"


class SecondProposalTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        out = BytesIO()
        Image.new("RGB", (80, 60)).save(out, format="PNG")
        cls.png = out.getvalue()

    def test_sole_literal_call_preserves_intent(self):
        for text, action in (
            ("The format cell is visible.\n" + block("import pyautogui\npyautogui.click(3,4)"),
             Action("click", {"x": 3, "y": 4})),
            (block("press('return')", "py"), Action("press", {"key": "enter"})),
            (block("pyautogui.click(6,7,button='middle')"), Action("middle_click", {"x": 6, "y": 7})),
            (block("computer.wait(seconds=2)"), Action("wait", {"seconds": 2})),
            (block("computer.terminate(status='failure', answer='modal')"), Action("blocked", {"reason": "modal"})),
            (block("write('json {field}')"), Action("type", {"text": "json {field}"})),
            ('{"kind":"type","args":{"text":"```"}}', Action("type", {"text": "```"})),
        ):
            with self.subTest(text=text):
                self.assertEqual(single_action_retry(text, self.png), action)

    def test_ambiguous_extra_or_nongui_content_is_refused(self):
        control = block("pyautogui.press('enter')")
        for text in (control + "\n" + control, "pyautogui.click(4,5)\n" + control,
                     "press ('a')\n" + control, control + "\nOr click Cancel.",
                     "import os\n" + control, '{"kind":"done","args":{"answer":"ok"}}\n' + control,
                     block("print({'kind':'done','args':{'answer':'ok'}})"), block("import os\npyautogui.click(2,3)"),
                     block("pyautogui.press('a'); pyautogui.press('b')"), block("pyautogui.press('a',presses=2)"),
                     block("pyautogui.click(f(),3)"), block("pyautogui.click(-1,3)"),
                     block("if x: pyautogui.click(1,2)"), block("computer.terminate(status=[])"),
                     block("pyautogui.click(3,4)", "sh"), "pyautogui.press('a')"):
            with self.subTest(text=text), self.assertRaises(ValueError):
                single_action_retry(text, self.png)

    def test_fenced_terminal_retry_still_invokes_independent_critic(self):
        env = Mock(spec=["execute", "observe"])
        env.observe.return_value = self.png
        model = Mock(spec=["complete"])
        model.complete.side_effect = [
            Reply('{"obligations":["save"],"constraints":[]}', 1, 1), Reply("Inspect result.", 1, 1),
            Reply(block("pyautogui.press('a')") + "\n" + block("pyautogui.press('b')"), 1, 1),
            Reply(block("computer.terminate(status='success',answer='saved')"), 1, 1)]
        episode = Episode("Save the document", env, model, Graph(), Settings(), None)
        episode.critique = Mock(side_effect=Halt("unverified", "test review rejected the claim"))
        with self.assertRaises(Halt) as end:
            episode.execute()
        self.assertEqual(end.exception.status, "unverified")
        episode.critique.assert_called_once_with("saved")
        env.execute.assert_not_called()
        first, second = [c.args for c in model.complete.call_args_list if c.args[0] == "solver"]
        self.assertEqual(first[2], second[2])
        self.assertTrue(second[1]["_single_action_retry"])
