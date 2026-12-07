"""Actual production protocol fixtures, role retry and shared native entry gates."""
import copy
import json
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from additive.agent import MinimalGUIAgent, ProtocolFailure
from additive.config import ARMS, make_config
from additive.actions import normalize_action
from additive.protocol import decode_object, normalize_plan, normalize_typed_action
from python.recovery import normalize_role_value
from python.gui_normalize import normalize_code
from test_additive_agent import FakeClient, FakeEnv, task, workspace_temp
from additive.experiment import run_training_stream, run_heldout
from additive.evolution import Registry


class AdaptationTests(unittest.TestCase):
    def test_real_failed_outputs(self):
        path = ROOT.parent/'jz-additive-six-arm-20261107/protocol-failure-fixtures.json'
        rows = json.loads(path.read_text(encoding='utf-8-sig'))
        self.assertEqual(len(rows), 22)
        accepted, rejected = 0, 0
        for row in rows:
            event = row['events'][-1]
            role, raw = event['role'], event['output']
            original = copy.deepcopy(raw)
            agent = MinimalGUIAgent(make_config(row['arm']), type('Client', (), {'live':False})())
            try:
                answer = normalize_plan(raw) if role=='planner' else normalize_typed_action(raw)
                agent._accept(role, answer, event['input'])
                accepted += 1
            except ValueError:
                self.assertEqual(role, 'solver')
                self.assertTrue(' - wait(' in raw['action']['code'] or '**Observation:**' in raw['action']['code'])
                rejected += 1
            self.assertEqual(raw, original)
        self.assertEqual((accepted, rejected), (20, 2))

    def test_plan_preserves_structure_and_all_steps(self):
        raw = {'hypo':'premise', 'steps':[{'action':'click','unknown':'uncertain','x':n} for n in range(12)]}
        result = normalize_plan(raw)
        self.assertEqual(result['hypothesis'], 'premise')
        self.assertEqual([json.loads(s) for s in result['steps']], raw['steps'])
        self.assertIn('hypo', raw)
        with self.assertRaises(ValueError):normalize_plan({'hypo':'A','hypothesis':'B'})

    def test_decoder_rejects_duplicates_prose_nonfinite(self):
        self.assertEqual(decode_object('```json\n{"a":1}\n```'), {'a':1})
        for text in ('{"a":1,"a":2}', '{"a":NaN}', '[]', 'answer: {"a":1}', '```python\n{}\n```'):
            with self.subTest(text=text), self.assertRaises(ValueError):decode_object(text)

    def test_typed_action_and_aliases_still_use_static_gate(self):
        for action in ({'type':'pyautogui.click','x':10,'y':20},
                       {'type':'pyautogui.click','code':'10,20'},
                       {'type':'gui','codes':['pyautogui.click(10,20)']}):
            result = normalize_typed_action({'action':action})
            self.assertEqual(normalize_action(result['action']['code']), ['pyautogui.click(x=10, y=20)'])
        self.assertEqual(normalize_action('pyautogui.rightClick(10,20)'),
                         ["pyautogui.click(x=10, y=20, button='right')"])
        for raw in ({'type':'gui','codes':['pyautogui.click(1,2)','pyautogui.click(3,4)']},
                    {'type':'done','code':'pyautogui.click(1,2)'},
                    {'type':'pyautogui.click','code':'pyautogui.press("enter")'},
                    {'type':'pyautogui.click','code':'1,2','x':10}):
            with self.assertRaises(ValueError):normalize_typed_action({'action':raw})
        for code in ('pyautogui.rightClick(1,2,button="left")',
                     'pyautogui.rightClick(1,2);os.system("x")',
                     'pyautogui.rightClick(1,2,duration=20)',
                     'pyautogui.click(1,2) - wait(1) - pyautogui.click(3,4)'):
            with self.assertRaises(ValueError):normalize_action(code)

    def test_main_jz_uses_same_adapter_without_inventing_sources(self):
        row = {'hypo':'test','steps':[{'target':'visible menu'}], 'evidence_ids':['E7']}
        value = normalize_role_value('planner','plan',{'new_routes':[row]})
        self.assertEqual(value['new_routes'][0]['evidence_ids'], ['E7'])
        self.assertEqual(value['new_routes'][0]['hypothesis'], 'test')
        self.assertEqual(normalize_code('pyautogui.rightClick(1,2)'), "pyautogui.click(1, 2, button='right')")

    def test_failed_role_alone_retries_same_frame_in_every_arm(self):
        for arm in ARMS:
            class Client:
                live=False
                def __init__(self):self.calls=[];self.failed=False
                def complete(self,role,messages):
                    self.calls.append((role,copy.deepcopy(messages)))
                    if role=='converter':return {'app':'app','surface':'form','facts':[],'unknowns':[]}
                    if role=='planner':return {'hypo':'edit','steps':[{'action':'edit'}]*10,
                                              'progress_signal':'visible change','abandon_when':'unchanged'}
                    if not self.failed:
                        self.failed=True
                        return {'action':{'type':'gui','code':'pyautogui.click(1,2);pyautogui.click(3,4)'}}
                    return {'action':{'type':'gui','codes':['pyautogui.rightClick(1,2)']}}
            c=Client();a=MinimalGUIAgent(make_config(arm),c)
            out=a.next_action('edit form', b'fixed-screenshot')
            expected=(['converter','planner'] if ARMS[arm]['exploration'] else [])+['solver','solver']
            self.assertEqual([r for r,_ in c.calls],expected)
            self.assertEqual(c.calls[-1][1][1],c.calls[-2][1][1])
            self.assertIn('Protocol error:',c.calls[-1][1][-1]['content'])
            self.assertEqual(out['codes'], ["pyautogui.click(x=1, y=2, button='right')"])
            self.assertFalse(a.transitions)
            self.assertEqual(a.events[-2]['protocol_status'],'rejected')
            self.assertEqual(a.events[-1]['protocol_status'],'accepted')

    def test_ambiguous_output_has_bounded_repair_and_no_action(self):
        class Client:
            live=False
            def complete(self,role,messages):return {'action':{'type':'gui','code':'os.system("x")'}}
        a=MinimalGUIAgent(make_config('baseline'), Client())
        with self.assertRaises(ProtocolFailure):a.next_action('test', b'frame')
        self.assertEqual(a.requests,2)
        self.assertFalse(a.transitions)

    def test_engineering_skip_does_not_grade_or_stop_other_tasks(self):
        closed=[]
        class Client(FakeClient):
            def close(self):closed.append(True)
        def clients(directory,purpose):return Client()
        clients.live=False
        def environments(row):
            if row['task_id']=='bad':raise TimeoutError('VM boot failed before model/action')
            return FakeEnv()
        environments.live=False
        with workspace_temp() as tmp:
            config=make_config('baseline')
            report=run_training_stream(config,[task('bad'),task('good')],Path(tmp)/'train',clients,environments)
            self.assertEqual(report['status'],'completed')
            self.assertIsNone(report['results'][0]['official_score'])
            self.assertEqual(report['results'][0]['skip_kind'],'engineering_skip')
            self.assertEqual(report['results'][0]['actual_requests'],0)
            self.assertEqual(report['results'][1]['official_score'],1)
            reg=Registry(Path(tmp)/'train/registry',config)
            held=run_heldout(config,[task('bad','heldout'),task('unseen','heldout')],Path(tmp)/'held',
                             clients,environments,registry=reg)
            self.assertEqual(len(held),2)
            self.assertIsNone(held[0]['official_score'])
            self.assertEqual(held[1]['official_score'],1)
        self.assertEqual(len(closed),4)


if __name__ == '__main__':unittest.main()
