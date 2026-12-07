"""Input semantics and uncertain transport must survive the engineering repair."""
import ast
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from sage3 import Trace, run
from sage3.actions import Action
from sage3.osworld import OSWorldEnvironment, paste_command
from test_sage3 import Desktop, Model, native_desktop, png


class ClipboardTests(unittest.TestCase):
    def test_generated_paste_preserves_literal_internal_text_and_final_enter(self):
        for text in ('网址测试\n', 'cat << EOF\nprint("x")\nEOF\n', 'a\r\n', 'indented\n    value\t中', '\n'):
            with self.subTest(text=text):
                command = paste_command(text)
                ast.parse(command)
                self.assertEqual(command.rstrip().endswith("pyautogui.press('enter')"), text.endswith('\n'))
                if text != '\n':
                    tree = ast.parse(command)
                    value = next(n.value.value for n in tree.body if isinstance(n, ast.Assign)
                                 and any(isinstance(t, ast.Name) and t.id == '_sage_text' for t in n.targets))
                    expected = text[:-1] if text.endswith('\n') else text
                    if text.endswith('\r\n'):expected = expected[:-1]
                    self.assertEqual(value, expected)
                    self.assertIn("selection='PRIMARY'", command)

    def test_ascii_plain_typing_stays_direct_and_clipboard_failure_is_not_replayed(self):
        desktop = native_desktop(png('white'))
        env = OSWorldEnvironment(desktop, {'screenshot':png('white')})
        env.execute(Action('type', {'text':'plain text'}))
        self.assertIn("pyautogui.write('plain text'", desktop.step.call_args.args[0])
        desktop.controller.execute_python_command.return_value = {'status':'success','returncode':1,'error':'Tk unavailable'}
        before = desktop.controller.execute_python_command.call_count
        with self.assertRaises(RuntimeError):
            env.execute(Action('type', {'text':'url\n'}))
        self.assertEqual(desktop.controller.execute_python_command.call_count, before+1)

    def test_model_connection_cause_is_recorded_without_secrets_or_retries(self):
        model = Model()
        calls = []
        def complete(*args):
            calls.append(args)
            try:raise ConnectionResetError('secret-in-exception')
            except ConnectionResetError as cause:raise RuntimeError('secret-in-wrapper') from cause
        model.complete = complete
        with TemporaryDirectory() as tmp:
            trace = Trace(Path(tmp)/'case')
            result = run('green', Desktop(), model, trace=trace)
            events = [json.loads(x) for x in (trace.directory/'events.jsonl').read_text().splitlines()]
            failure = next(e for e in events if e['event']=='model_error')
            self.assertEqual(failure['exception_chain'], ['RuntimeError','ConnectionResetError'])
            self.assertNotIn('secret',json.dumps(events))
        self.assertEqual((result.status,len(calls),result.unknown_usage),('model_error',1,1))


if __name__=='__main__':unittest.main()
