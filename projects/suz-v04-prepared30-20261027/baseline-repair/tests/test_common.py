import io
import json
import sys
import tempfile
import unittest
import faulthandler
faulthandler.dump_traceback_later(30, repeat=False)
from pathlib import Path
from unittest.mock import patch
from PIL import Image

ROOT=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(ROOT),str(ROOT/'adapted')]
from adapters.methods import MethodAgent
from adapters.common_executor import CommonOpenCUA
from infra.runtime import RunStop

class Fake:
    testing=True
    def __init__(self, outputs):self.outputs=list(outputs);self.calls={};self.payloads=[];self.roles=[]
    @property
    def spent(self):return len(self.calls)*.01
    def complete(self,role,payload):
        if not self.outputs:raise AssertionError('Unexpected call '+role)
        self.roles.append(role);self.payloads.append(json.loads(json.dumps(payload)))
        value=self.outputs.pop(0)
        self.calls[len(self.calls)+1]=dict(role=role,usage={'prompt_tokens':10,'completion_tokens':10})
        if isinstance(value,BaseException):raise value
        return value

def screen(color='white'):
    stream=io.BytesIO();Image.new('RGB',(640,480),color).save(stream,format='PNG')
    return {'screenshot':stream.getvalue()}

def action(code):return '## Thought:\nUse observed evidence.\n## Action:\n```python\n'+code+'\n```'
def cfg(arm):return dict(method=arm,benchmark='osworld',solver_model='glm-5.3-flash',role_model='glm-5.3-flash',
    max_output_tokens=4096,max_steps=100,external_vlm_adapter=True,coordinate_type='absolute',task_id='synthetic')

class Tests(unittest.TestCase):
    def test_vlaa_reflection_rejected_done_and_continue(self):
        f=Fake(['{"criteria":[{"text":"Visible success","exact_check":false}]}',
            action('pyautogui.click(320, 120)'),
            'Strategy signal = SWITCH. Same screen after click; try keyboard.',
            action('computer.terminate(status="success")'),
            '{"complete":false,"reason":"Not complete","missing_steps":"Save visibly"}',
            '{"criteria":[{"text":"Visible success","exact_check":false}]}',
            action("pyautogui.hotkey('ctrl','s')")])
        with tempfile.TemporaryDirectory() as tmp:
            a=MethodAgent(cfg('vlaa_gui'),tmp,f)
            self.assertIn('320',a.predict('Synthetic test',screen())[1][0])
            self.assertNotEqual(a.predict('Synthetic test',screen())[1],['DONE'])
            self.assertIn('hotkey',a.predict('Synthetic test',screen('blue'))[1][0])
            solvers=[p for r,p in zip(f.roles,f.payloads) if r=='solver']
            self.assertIn('SWITCH',json.dumps(solvers[1]))
            self.assertIn('Save visibly',json.dumps(solvers[2]))
            self.assertEqual(f.roles.count('solver'),3)
            self.assertFalse(any('grounding' in r.lower() for r in f.roles))
            self.assertIsNone(a.executor.bridge)
            self.assertFalse(f.outputs)

    def test_asm_recall_flows_into_same_executor(self):
        memory={'anchors':[dict(type='context_info',content='Blue input is the target',
                  evidence=[dict(step=1,observation='Blue input visible')],links=[])],'invalidate':[]}
        f=Fake([json.dumps({'memory':memory}),action('pyautogui.click(320,120)'),
            '{"subgoal":"Check saved state","anchor_ids":["a00001"],"reason":"Relevant input"}',
            '{"memory":{"anchors":[],"invalidate":[]}}',action('computer.terminate(status="success")')])
        with tempfile.TemporaryDirectory() as tmp:
            a=MethodAgent(cfg('asm'),tmp,f)
            self.assertIn('320',a.predict('Synthetic test',screen())[1][0])
            self.assertEqual(a.predict('Synthetic test',screen('blue'))[1],['DONE'])
            self.assertIn('Blue input is the target',json.dumps(f.payloads[-1]))
            self.assertEqual(f.roles,['asm/memory-update','solver','asm/retrieve','asm/memory-update','solver'])
            self.assertNotIn('"action":',f.payloads[0]['messages'][0]['content'])
            self.assertEqual(a.asm.previous['actions'],['DONE'])

    def test_agent_s_dag_subtask_transition_memory_isolation(self):
        nodes=[dict(name='First',info='First synthetic operation'),dict(name='Second',info='Second synthetic operation')]
        dag={'dag':{'nodes':nodes,'edges':[[nodes[0],nodes[1]]]}}
        # Native Manager emits its existing JSON DAG format; all actions come from OpenCUA.
        f=Fake(['Synthetic query?','Generic UI advice.','Use visible result.','Do first then second.',
            '<json>'+json.dumps(dag)+'</json>',action('pyautogui.click(100,100)'),
            'First completed.',action('computer.terminate(status="success")'),
            action('pyautogui.click(200,200)'),
            'First episode summary.',
            'Second completed.',action('computer.terminate(status="success")'),
            'Episode summary.','Task summary.'])
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);bank=root/'bank';(bank/'kb/linux').mkdir(parents=True)
            (bank/'provenance.json').write_text(json.dumps(dict(independent_preparation=True,
                excluded_evaluation_tasks=True,test_fixture_only=True)))
            for kind in ['episodic','narrative']:(bank/f'kb/linux/{kind}_memory.json').write_text('{}')
            with patch('gui_agents.s1.core.Manager.calculate_tokens',return_value=(0,0)):
                a=MethodAgent({**cfg('agent_s1_fixed'),'fixed_memory_path':str(bank)},root/'run',f)
                self.assertIn('100',a.predict('Synthetic test',screen())[1][0])
                self.assertIn('200',a.predict('Synthetic test',screen('blue'))[1][0])
                self.assertEqual(a.predict('Synthetic test',screen('green'))[1],['DONE'])
            self.assertEqual(f.roles.count('solver'),4)
            self.assertFalse(any('grounding' in r.lower() for r in f.roles))
            self.assertEqual(json.loads((bank/'kb/linux/narrative_memory.json').read_text()),{})
            self.assertTrue(json.loads((root/'run/memory/linux/narrative_memory.json').read_text()))
            self.assertFalse(f.outputs)

    def test_stops_do_not_retry_as_native_worker(self):
        f=Fake(['{"memory":{"anchors":[],"invalidate":[]}}',RunStop('Shared budget exhausted')])
        with tempfile.TemporaryDirectory() as tmp:
            a=MethodAgent(cfg('asm'),tmp,f)
            _,actions,info=a.predict('Test',screen())
            self.assertEqual(actions,['FAIL']);self.assertTrue(info['engineering_stop'])
            self.assertEqual(len(f.calls),2)

    def test_identical_executor_input_for_identical_guidance(self):
        payloads=[]
        for method in ['vlaa_gui','asm','agent_s1_fixed']:
            f=Fake([action('pyautogui.click(10,20)')])
            with tempfile.TemporaryDirectory() as tmp:
                a=CommonOpenCUA(cfg(method),tmp,f)
                a.step('Same task',screen(),{})
                payloads.append(f.payloads[0])
        self.assertEqual(payloads[0],payloads[1]);self.assertEqual(payloads[1],payloads[2])

    def test_cross_task_and_invalid_action_rejected(self):
        f=Fake([action('pyautogui.click(10,20)')])
        with tempfile.TemporaryDirectory() as tmp:
            a=CommonOpenCUA(cfg('asm'),tmp,f);a.step('One',screen(),{})
            with self.assertRaises(ValueError):a.step('Two',screen(),{})
        f=Fake([action("__import__('os').system('echo bad')")]*2)
        from opencua_base.python.runtime import RunStop as BaseStop
        with tempfile.TemporaryDirectory() as tmp:
            a=CommonOpenCUA(cfg('asm'),tmp,f)
            with self.assertRaises(BaseStop):a.step('One',screen(),{})
        self.assertEqual(len(f.calls),2)

    def test_oversized_action_is_repaired_with_explicit_batch_limits(self):
        f=Fake([action('\n'.join('pyautogui.click(10,20)' for _ in range(21))),action('pyautogui.click(10,20)')])
        with tempfile.TemporaryDirectory() as tmp:
            agent=CommonOpenCUA(cfg('asm'),tmp,f)
            self.assertEqual(agent.step('One operation',screen(),{})[1],['pyautogui.click(10, 20)'])
            self.assertEqual(len(f.calls),2)
            self.assertIn('at most 20 direct calls',json.dumps(f.payloads[-1]))
            self.assertEqual(len(agent.actions),1)

if __name__=='__main__':unittest.main()
