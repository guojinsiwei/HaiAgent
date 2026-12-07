from io import BytesIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock

from PIL import Image

from sage10 import Graph, Reply, Settings
from sage10.actions import Action, parse_sequence, single_action_retry
from sage10.osworld import OSWorldEnvironment
from sage10.roles import role_instructions
from sage10.core import monitor_object
from sage10.runtime import Episode
from sage10.maintenance import RepairPolicy
from sage10.records import Trace
from sage10.session import Halt


class ActionRecoveryTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        buf = BytesIO()
        Image.new("RGB", (1400, 800)).save(buf, format="PNG")
        cls.frame = buf.getvalue()

    def test_real_middle_click_reaches_native_dispatch_with_exact_button_and_pixels(self):
        text = "pyautogui.click(x=1347, y=499, button='middle')"
        with self.assertRaises(ValueError):
            parse_sequence(text, self.frame)
        action, = parse_sequence(text, self.frame, extended=True)
        env = OSWorldEnvironment(Mock(action_space="pyautogui"), {"screenshot": self.frame})
        env.step = Mock()
        env.execute(action)
        env.step.assert_called_once_with("pyautogui.click(1347,499,button='middle')")

    def test_monitor_keeps_one_literal_object_and_rejects_ambiguous_envelopes(self):
        value = '{"progress":false,"replan":false,"evidence":"literal {field}"}'
        for text in (value, "The dialog is open.\n" + value,
                     "The dialog is open.\n```json\n" + value + "\n```"):
            self.assertEqual(monitor_object(text)["evidence"], "literal {field}")
        for text in (value + value, '[' + value + ']', value + " trailing claim",
                     '{"progress":false,"progress":true}', "```python\n" + value + "\n```",
                     '{"other":true}\n```json\n' + value + '\n```'):
            with self.assertRaises(ValueError):
                monitor_object(text)

    def test_literal_wait_checks_the_original_duration(self):
        raw = "computer.wait(seconds=2)"
        with self.assertRaises(ValueError):
            parse_sequence(raw, self.frame)
        self.assertEqual(parse_sequence(raw, self.frame, extended=True), [Action("wait", {"seconds": 2})])
        for value in ["True", "99", "'2'", "-1", "x()"]:
            with self.assertRaises(ValueError):
                parse_sequence(f"computer.wait(seconds={value})", self.frame, extended=True)

    def test_strict_retry_uses_same_frame_and_has_one_decision_left(self):
        env, model = Mock(spec=["execute", "observe"]), Mock(spec=["complete"])
        env.observe.return_value = self.frame
        model.complete.side_effect = [
            Reply("```python\npyautogui.click(2,3)\n```\n```python\npyautogui.click(4,5)\n```", 1, 1),
            Reply('{"kind":"click","args":{"x":6,"y":7}}', 1, 1),
        ]
        episode = Episode("Select the visible cell", env, model, Graph(), Settings(max_actions=5), None)
        episode.observe()
        episode.result.actions = 4
        self.assertEqual(episode.solve(), Action("click", {"x": 6, "y": 7}))
        first, second = [call.args for call in model.complete.call_args_list]
        self.assertEqual(first[2], second[2])
        self.assertEqual(second[1]["remaining_gui_actions"], 1)
        self.assertTrue(second[1]["_single_action_retry"])
        self.assertIn("bare JSON", role_instructions("solver", second[1], "semantic"))
        env.execute.assert_not_called()
        self.assertEqual(episode.result.calls, 2)
        self.assertFalse(episode.pending)

    def test_invalid_second_proposal_cannot_dispatch_or_skip_review(self):
        invalid = ['{"kind":"click","args":{"x":-1,"y":0}}', '{"kind":"wait","kind":"done","args":{}}',
                   '[{"kind":"done","args":{"answer":"ok"}}]', 'Comment: {"kind":"done","args":{"answer":"ok"}}']
        for raw in invalid:
            with self.subTest(raw=raw), self.assertRaises(ValueError):
                single_action_retry(raw, self.frame)
        env, model = Mock(spec=["execute", "observe"]), Mock(spec=["complete"])
        env.observe.return_value = self.frame
        model.complete.return_value = Reply("invalid", 1, 1)
        episode = Episode("Check the window", env, model, Graph(), Settings(), None)
        episode.observe()
        with self.assertRaises(Halt) as error:
            episode.solve()
        self.assertEqual(error.exception.status, "protocol_error")
        self.assertEqual(episode.result.calls, 2)
        env.execute.assert_not_called()

    def test_uncertifiable_blocks_with_repair_enabled_reach_fresh_solver_and_execute(self):
        env, model = Mock(spec=["execute", "observe"]), Mock(spec=["complete"])
        env.observe.return_value = self.frame
        first = "```python\npyautogui.click(2,3)\n```\n```python\npyautogui.click(4,5)\n```"
        model.complete.side_effect = [Reply('{"obligations":["select a cell"],"constraints":[]}', 1, 1),
                                      Reply("Select the requested cell.", 1, 1), Reply(first, 1, 1),
                                      Reply('{"kind":"click","args":{"x":6,"y":7}}', 1, 1)]
        with TemporaryDirectory(dir=Path(__file__).resolve().parents[1]) as tmp:
            trace = Trace(Path(tmp) / "case", save_frames=False)
            episode = Episode("Select a cell", env, model, Graph(), Settings(max_actions=1), trace, RepairPolicy())
            with self.assertRaises(Halt) as stop:
                episode.execute()
            self.assertEqual(stop.exception.status, "action_limit")
            record = json.loads((trace.directory / "repairs.jsonl").read_text())
            self.assertEqual((record["event"], record["source_request"]), ("unrepairable", 3))
            self.assertEqual(episode.recovery.calls, 0)
        calls = [call.args for call in model.complete.call_args_list]
        self.assertEqual([call[0] for call in calls], ["converter", "planner", "solver", "solver"])
        self.assertEqual(calls[-1][2], calls[-2][2])
        self.assertTrue(calls[-1][1]["_single_action_retry"])
        self.assertEqual(episode.result.repair_calls, 0)
        env.execute.assert_called_once_with(Action("click", {"x": 6, "y": 7}))

    def test_legacy_repair_request_preserves_fields_and_model_call(self):
        env, model = Mock(spec=["execute", "observe"]), Mock(spec=["complete"])
        env.observe.return_value = self.frame
        model.complete.side_effect = [Reply('```json\n{"kind":"wait","args":2}', 1, 1),
                                      Reply('{"kind":"wait","args":{"seconds":2}}', 1, 1)]
        with TemporaryDirectory(dir=Path(__file__).resolve().parents[1]) as tmp:
            episode = Episode("Wait", env, model, Graph(), Settings(memory_mode="v4"),
                              Trace(Path(tmp) / "case"), RepairPolicy())
            episode.observe()
            self.assertEqual(episode.solve(), Action("wait", {"seconds": 2}))
        solver, repair = [call.args for call in model.complete.call_args_list]
        self.assertEqual((solver[0], repair[0]), ("solver", "repair"))
        self.assertNotIn("middle_click", repair[1]["required_fields"])
        self.assertEqual(episode.result.repair_calls, 1)

    def test_certified_middle_click_survives_semantic_format_repair(self):
        env, model = Mock(spec=["execute", "observe"]), Mock(spec=["complete"])
        env.observe.return_value = self.frame
        model.complete.side_effect = [
            Reply('```json\n{"action_type":"middle_click","parameters":{"x":20,"y":18}}', 1, 1),
            Reply('{"kind":"middle_click","args":{"x":20,"y":18}}', 1, 1),
        ]
        with TemporaryDirectory(dir=Path(__file__).resolve().parents[1]) as tmp:
            episode = Episode("Open link", env, model, Graph(), Settings(),
                              Trace(Path(tmp) / "case"), RepairPolicy())
            episode.observe()
            self.assertEqual(episode.solve(), Action("middle_click", {"x": 20, "y": 18}))
        self.assertEqual(episode.result.repair_calls, 1)
