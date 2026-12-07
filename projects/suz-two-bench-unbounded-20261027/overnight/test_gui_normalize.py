import ast
import unittest
from gui_normalize import normalize_code, normalize_response, validate_actions


class GUICompatibility(unittest.TestCase):
    def test_literals_and_loop(self):
        code = 'lines=["a", "b"]\nfor line in lines:\n pyautogui.write(line)\n pyautogui.press("enter")'
        self.assertEqual(normalize_code(code).splitlines(), ["pyautogui.write('a')", "pyautogui.press('enter')", "pyautogui.write('b')", "pyautogui.press('enter')"])

    def test_helper_and_ignored_failsafe_assignment(self):
        code = '''import pyautogui, time
pyautogui.FAILSAFE = False
def drag(x, y, ctrl=False):
 if ctrl:
  pyautogui.keyDown('ctrl')
 pyautogui.moveTo(x,y)
 pyautogui.mouseDown()
 pyautogui.moveTo(x,y+20,duration=0.2)
 pyautogui.mouseUp()
 if ctrl:
  pyautogui.keyUp('ctrl')
drag(20,30)
drag(40,50,ctrl=True)
'''
        output = normalize_code(code)
        self.assertNotIn('FAILSAFE', output)
        self.assertEqual(len(output.splitlines()), 10)
        self.assertIn('pyautogui.moveTo(40, 70, duration=0.2)', output)
        self.assertEqual(output.count("pyautogui.keyDown('ctrl')"), 1)

    def test_long_wait_preserved_and_split(self):
        values = validate_actions(['pyautogui.sleep(300)'])
        calls = ast.parse('\n'.join(values)).body
        self.assertEqual(sum(n.value.args[0].value for n in calls), 300)
        self.assertEqual(len(calls), 10)

    def test_large_batch_preserved(self):
        actions = ['for i in range(30):\n pyautogui.press("tab")']
        self.assertIs(validate_actions(actions), actions)
        self.assertEqual(len(actions), 2)
        self.assertEqual(sum(len(ast.parse(a).body) for a in actions), 30)

    def test_concat_and_alias(self):
        self.assertEqual(normalize_code('import pyautogui as pg\ns=("hello" " world")\npg.write(s)'), "pyautogui.write('hello world')")

    def test_terminal(self):
        self.assertIn('computer.terminate', normalize_code('import pyautogui\ncomputer.terminate(status="success")'))

    def test_response_preserves_thought(self):
        text = '## Thought:\nKeep this.\n## Action:\n```python\nx=1\npyautogui.click(x,2)\n```'
        result = normalize_response(text)
        self.assertIn('Keep this.', result)
        self.assertIn('pyautogui.click(1, 2)', result)

    def test_reject_non_gui_and_unbounded_code(self):
        cases = ['open("x")', 'import os\nos.system("x")', 'while True:\n pyautogui.click(1,2)',
                 'pyautogui.click(getattr(x,"y"))', 'pyautogui.__dict__.clear()',
                 'def f():\n f()\nf()', 'for i in range(999999):\n pyautogui.click(1,2)',
                 'pyautogui.click(*[1,2])', 'pyautogui.some_unknown_api(1)',
                 'x=__import__("os")\npyautogui.click(1,2)']
        for code in cases:
            with self.subTest(code=code), self.assertRaises((ValueError, TypeError, SyntaxError)):
                normalize_code(code)

    def test_bad_tail_rejected_before_execution_plan(self):
        with self.assertRaises(ValueError):
            normalize_code('pyautogui.click(1,2)\nopen("x")')


if __name__ == '__main__':
    unittest.main()
