"""Offline action protocol tests: no imported GUI library or desktop use."""

from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from additive.actions import normalize_action


class ActionTests(unittest.TestCase):
    def test_supported_literal_calls_roundtrip(self):
        cases = [
            "pyautogui.click(100, 200)",
            "pyautogui.click(button='right')",
            "pyautogui.click(0, 19999, clicks=2, interval=0.5)",
            "pyautogui.doubleClick(100, 200, duration=1)",
            "pyautogui.moveTo(0, 0, 2)",
            "pyautogui.dragTo(99, 88, duration=2, button='left')",
            "pyautogui.hotkey('ctrl', 'a')",
            "pyautogui.hotkey('ctrl', 'shift', 's', interval=0.1)",
            "pyautogui.press('enter')",
            "pyautogui.press('tab', presses=5, interval=0.1)",
            "pyautogui.press(['left', 'right'])",
            "pyautogui.write('line one\\nline two', interval=0.01)",
            "pyautogui.scroll(-10, x=10, y=20)",
            "pyautogui.scroll(10)",
            "pyautogui.sleep(2)",
            "pyautogui.sleep(seconds=0)",
            "pyperclip.copy('中文 😀')",
        ]
        for code in cases:
            with self.subTest(code=code):
                normalized = normalize_action(code)
                self.assertEqual(len(normalized), 1)
                self.assertEqual(normalize_action(normalized[0]), normalized)

    def test_normalizes_keywords_and_literals_without_eval(self):
        self.assertEqual(normalize_action("pyautogui.click(y=20, x=10)"),
                         ["pyautogui.click(x=10, y=20)"])
        self.assertEqual(normalize_action("pyautogui.sleep(seconds=1)"),
                         ["pyautogui.sleep(1)"])
        self.assertEqual(normalize_action("pyperclip.copy(text='你好')"),
                         ["pyperclip.copy('你好')"])

    def test_forbids_code_programs_and_terminal_sentinels(self):
        invalid = [
            "import pyautogui; pyautogui.click(1, 2)",
            "pyautogui.click(1,2); pyautogui.click(3,4)",
            "for i in range(1000): pyautogui.click(1,2)",
            "while True: pyautogui.click(1,2)",
            "pyautogui.click(int('1'), 2)",
            "pyautogui.click(1+1, 2)",
            "getattr(pyautogui, 'click')(1,2)",
            "pyautogui.click(*[1,2])",
            "pyautogui.click(**{'x':1,'y':2})",
            "computer.terminate(status='success')",
            "os.system('echo test')",
            "eval('pyautogui.click(1,2)')",
            "pyautogui.screenshot()",
            "pyautogui.keyDown('ctrl')",
            "pyautogui.FAILSAFE=False",
        ]
        for code in invalid:
            with self.subTest(code=code), self.assertRaises(ValueError):
                normalize_action(code)

    def test_coordinates_are_paired_bounded_integer_pixels(self):
        for code in (
            "pyautogui.click(-1, 2)", "pyautogui.click(20000, 2)",
            "pyautogui.click(True, 2)", "pyautogui.click(1.5, 2)",
            "pyautogui.click(x=3)", "pyautogui.moveTo()", "pyautogui.dragTo(3)",
            "pyautogui.scroll(1, x=10)",
        ):
            with self.subTest(code=code), self.assertRaises(ValueError):
                normalize_action(code)

    def test_repeat_bounds_and_total_explicit_wait(self):
        for code in (
            "pyautogui.click(clicks=3)", "pyautogui.click(clicks=0)",
            "pyautogui.click(clicks=True)", "pyautogui.click(clicks=2, interval=2)",
            "pyautogui.doubleClick(duration=2, interval=0.5)",
            "pyautogui.press('tab', presses=6)",
            "pyautogui.press(['a','b','c'], presses=2)",
            "pyautogui.press('tab', presses=5, interval=1)",
            "pyautogui.hotkey('ctrl','a',interval=2)",
            "pyautogui.hotkey('a','b','c','d','e','f')",
            "pyautogui.write('abcd', interval=1)",
            "pyautogui.sleep(2.01)", "pyautogui.sleep(-1)",
            "pyautogui.sleep(True)", "pyautogui.sleep(1e999)",
            "pyautogui.moveTo(1,2,3)", "pyautogui.scroll(-11)",
            "pyautogui.scroll(11)", "pyautogui.scroll(0)",
        ):
            with self.subTest(code=code), self.assertRaises(ValueError):
                normalize_action(code)

    def test_unknown_duplicate_and_invalid_parameters_rejected(self):
        for code in (
            "pyautogui.click(1,2,x=4)", "pyautogui.click(x=1,x=2,y=3)",
            "pyautogui.click(1,2,_pause=False)", "pyautogui.click(button='unknown')",
            "pyautogui.doubleClick(clicks=2)", "pyautogui.hotkey('ctrl',wait=1)",
            "pyautogui.hotkey()", "pyautogui.press()", "pyautogui.press([])",
            "pyautogui.press('undefined_key')", "pyautogui.press(['a', 1])",
            "pyautogui.write(['enter'])", "pyautogui.write('中文')",
            "pyperclip.copy(123)", "pyperclip.copy('')", "pyautogui.copy('text')",
            "pyperclip.click(1,2)", "pyautogui.sleep()",
        ):
            with self.subTest(code=code), self.assertRaises(ValueError):
                normalize_action(code)

    def test_text_length_nul_and_escaped_quotes(self):
        self.assertEqual(normalize_action("pyperclip.copy(" + repr("字" * 2000) + ")"),
                         ["pyperclip.copy(" + repr("字" * 2000) + ")"])
        for value in ("a" * 2001, "a\x00b"):
            with self.subTest(length=len(value)), self.assertRaises(ValueError):
                normalize_action("pyperclip.copy(" + repr(value) + ")")
        text = "'); __import__('os').system('echo bad'); #"
        self.assertEqual(normalize_action("pyperclip.copy(" + repr(text) + ")"),
                         ["pyperclip.copy(" + repr(text) + ")"])


if __name__ == "__main__":
    unittest.main()
