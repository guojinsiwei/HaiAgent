from dataclasses import asdict
from io import BytesIO
import json
from pathlib import Path
import unittest

from PIL import Image
from sage7.actions import parse_sequence


class WrapperTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        buffer = BytesIO()
        Image.new("RGB", (640, 480)).save(buffer, "PNG")
        cls.image = buffer.getvalue()

    def test_v4_failed_action_excerpts_keep_literal_arguments(self):
        path = Path(__file__).parent / "fixtures" / "v4_action_wrapper.json"
        for entry in json.loads(path.read_text(encoding="utf-8"))["cases"]:
            with self.subTest(request=entry["source_request"]):
                [action] = parse_sequence("```python\n" + entry["code_excerpt"] + "\n```", self.image)
                self.assertEqual(asdict(action), entry["expected"])

    def test_wrapper_rejects_ambiguous_or_unsupported_input(self):
        for code in ("action(action(pyautogui.click(1,1)))",
                     "action(pyautogui.click(1,1), pyautogui.press('enter'))",
                     "action(pyautogui.click(x=1,y=1), times=2)",
                     "action(pyautogui.click(x=lookup(),y=1))",
                     "action(pyautogui.click(x=641,y=1))",
                     "action(computer.terminate(status='success'))",
                     "action(os.remove('file'))"):
            with self.subTest(code=code), self.assertRaises(ValueError):
                parse_sequence(code, self.image)
