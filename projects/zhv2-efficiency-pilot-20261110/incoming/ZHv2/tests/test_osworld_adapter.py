"""Historical wire-format regressions; no model or GUI calls."""
import json
from pathlib import Path
import sys
import unittest
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from additive.actions import normalize_action
from additive.protocol import normalize_typed_action
from python.gui_normalize import normalize_response,normalize_code


def dispatch(action):
    value=normalize_typed_action({'action':action})['action']
    return normalize_action(value['code']) if value['type']=='gui' else value['type']


class OSWorldAdapterTests(unittest.TestCase):
    def test_historical_equivalent_key_and_pointer_encodings(self):
        examples=[
            ({'type':'key','value':'esc'}, "pyautogui.press('esc')"),
            ({'type':'hotkey','codes':['esc']}, "pyautogui.hotkey('esc')"),
            ({'type':'moveTo','codes':[17,309]}, 'pyautogui.moveTo(x=17, y=309)'),
            ({'type':'pyautogui.click','code':[984,127]}, 'pyautogui.click(x=984, y=127)'),
            ({'type':'gui','codes':['press','esc']}, "pyautogui.press('esc')"),
            ({'type':'gui','codes':['pyautogui.press','esc']}, "pyautogui.press('esc')"),
            ({'type':'key','code':'ctrl alt t'}, "pyautogui.hotkey('ctrl', 'alt', 't')"),
        ]
        for raw,expected in examples:
            with self.subTest(raw=raw):
                self.assertEqual(dispatch(raw),[expected])
                native=normalize_response(json.dumps({'action':raw}))
                self.assertIn(expected,native)

    def test_official_computer13_subset_keeps_absolute_pixels(self):
        cases=[({'action_type':'CLICK','parameters':{'x':500,'y':300,'num_clicks':2}},
                'pyautogui.click(x=500, y=300, clicks=2)'),
               ({'action_type':'TYPING','parameters':{'text':' a\n'}}, "pyautogui.write(' a\\n')"),
               ({'action_type':'HOTKEY','parameters':{'keys':['Control_L','A']}},
                "pyautogui.hotkey('ctrlleft', 'A')"),
               ({'type':'scroll','direction':'down','amount':3},'pyautogui.scroll(-3)'),
               ({'type':'click','coordinates':[500.0,300.0]},'pyautogui.click(x=500, y=300)')]
        for raw,expected in cases:
            with self.subTest(raw=raw):self.assertEqual(dispatch(raw),[expected])

    def test_aliases_preserve_text_and_key_semantics(self):
        self.assertEqual(normalize_action("pyautogui.hotkey('Control_L','Escape')"),
                         ["pyautogui.hotkey('ctrlleft', 'esc')"])
        self.assertEqual(normalize_action("pyautogui.write('Escape Control_L')"),
                         ["pyautogui.write('Escape Control_L')"])
        self.assertEqual(dispatch({'type':'hotkey','keys':['ctrl','a']}),["pyautogui.hotkey('ctrl', 'a')"])
        self.assertEqual(dispatch({'type':'press','keys':['a','b']}),["pyautogui.press(['a', 'b'])"])

    def test_no_guessed_scale_direction_action_or_extra_execution(self):
        cases=[{'type':'click','coordinates':[.5,.5]},
               {'type':'click','x':500,'y':300,'coordinate_space':'normalized_1000'},
               {'type':'click','x':500,'y':300,'coordinates':[1,2]},
               {'type':'key','value':'esc','keys':'enter'},
               {'type':'hotkey','keys':['ctrl'],'codes':['alt']},
               {'type':'scroll','direction':'down'},
               {'type':'scroll','direction':'down','amount':-2},
               {'type':'gui','codes':['os.system','bad']},
               {'type':'gui','codes':['pyautogui.press("esc")','pyautogui.click(1,2)']},
               {'type':'done','code':'pyautogui.click(1,2)'},
               {'type':'key','value':'__import__("os")'},
               {'action_type':'CLICK','parameters':{'x':10,'y':20},'x':11},
               {'type':'click','action_type':'press','x':10,'y':20},
               {'type':'press','keys':'esc','unexpected':1}]
        for raw in cases:
            with self.subTest(raw=raw),self.assertRaises((ValueError,SyntaxError)):dispatch(raw)

    def test_fences_and_native_wait_are_explicit_only(self):
        self.assertEqual(normalize_action('```python\npyautogui.press("Escape")\n```'),["pyautogui.press('esc')"])
        self.assertEqual(normalize_code('{"name":"computer.wait"}'),'pyautogui.sleep(2)')
        self.assertEqual(normalize_code('{"name":"computer.wait","parameters":{}}'),'pyautogui.sleep(2)')
        self.assertIn('pyautogui.sleep(2)',normalize_response('# Step: 1\n## Code:\n{"name":"computer.wait"}'))
        for raw in ('{"name":"computer.wait","command":"os.system(1)"}',
                    'pyautogui.press("esc")\nclaimed success', 'pyautogui.click(x=10,20)'):
            with self.assertRaises((ValueError,SyntaxError)):normalize_code(raw)
        self.assertIn('pyautogui.sleep(2)',normalize_response('```code\ncomputer.wait()\n```'))

    def test_native_finite_loop_unpacking_retains_order(self):
        code='for x,y in [(10,20),(30,40)]:\n    pyautogui.click(x,y)'
        self.assertEqual(normalize_code(code),'pyautogui.click(10, 20)\npyautogui.click(30, 40)')
        self.assertEqual(normalize_code("for ch in 'ab':\n    pyautogui.write(ch)"),
                         "pyautogui.write('a')\npyautogui.write('b')")
        for code in ('for pyautogui in [1]:\n    pyautogui.click(1,2)',
                     'for x,y in [(1,2,3)]:\n    pyautogui.click(x,y)',
                     'for x,y in get_coordinates():\n    pyautogui.click(x,y)'):
            with self.assertRaises(ValueError):normalize_code(code)
        # Minimal six-arm single-action semantics remain bounded.
        with self.assertRaises(ValueError):normalize_action('for x in [1,2]:\n    pyautogui.click(x,2)')

    def test_completion_is_still_a_claim_and_deliverables_are_not_dropped(self):
        self.assertIn("computer.terminate(status='success')",normalize_response('{"action":{"type":"done"}}'))
        with self.assertRaises(ValueError):
            normalize_response('{"action":{"type":"done"},"answer":"keep this deliverable"}')

    def test_terminal_alias_and_answer_gate_are_consistent_across_fences(self):
        for fence in ('python', 'py', 'code', ''):
            with self.subTest(fence=fence):
                self.assertIn("computer.terminate(status='fail')", normalize_response(
                    '```'+fence+'\ncomputer.terminate(status="failure")\n```'))
                with self.assertRaisesRegex(ValueError, 'FINAL_ANSWER_JSON'):
                    normalize_response('```'+fence+'\ncomputer.terminate(status="success",answer="important")\n```')
        for status in ('unknown', 'partial', 1, True):
            with self.assertRaises(ValueError):
                normalize_code('computer.terminate(status='+repr(status)+')')

    def test_real_history_newly_supported_encodings(self):
        folder=ROOT.parent/'jz-osworld-adapter-audit-20261107'
        wanted={'f183a490','934145dc','f66a0242','1bec3a1a','0f7be99b'}
        seen=set()
        for line in (folder/'cases.jsonl').read_text(encoding='utf-8').splitlines():
            row=json.loads(line)
            if row['id'][:8] in wanted:
                dispatch(row['raw']['action']);seen.add(row['id'][:8])
        self.assertEqual(seen,wanted)


if __name__=='__main__':unittest.main()
