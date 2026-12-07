"""Completion rejection must preserve the subsequent real WAIT in visual evidence."""
import json
import tempfile
import unittest
from unittest.mock import patch

from python.runtime import MeteredClient
from python.suz_agent import SUZAgent
from test_five_roles import ScriptedRoles, screenshot
from test_runtime import configuration, response


class RejectFirstCompletion(ScriptedRoles):
    def __init__(self):
        super().__init__(done_after=2)
        self.reviews=0

    def __call__(self,payload):
        value=super().__call__(payload)
        call=self.calls[-1]
        if call['role']=='converter':
            converted=json.loads(value['choices'][0]['message']['content'])
            for row in converted['transitions']:
                action=call['context']['evidence'][row['evidence_id']]['action']
                if action['arguments']['command']=='WAIT':
                    row['operation']='Wait for new visual evidence after completion rejection'
            return response(json.dumps(converted))
        if call['role']=='solver' and self.solver_count==4:
            return response('## Observation\nSynthetic screen\n## Thought\nRequest final review\n'
                '## Action\nFinish\n```python\ncomputer.terminate(status="success")\n```')
        if call['role']=='critic' and call['context']['stage']=='review':
            self.reviews+=1
            if self.reviews==1:
                return response(json.dumps({'decision':'revise','assessments':[
                    {'id':o['id'],'status':'unknown','frame_ids':[call['context']['frame_id']],
                     'reason':'Scripted verification gap','basis':'insufficient','next_step':'Inspect desktop'}
                    for o in call['context']['obligations']]}))
        return value


class WaitEvidenceTests(unittest.TestCase):
    def test_rejected_completion_wait_is_observed_and_converted_before_later_acceptance(self):
        with tempfile.TemporaryDirectory() as directory:
            cfg=configuration();cfg.update(monitor_every=1,route_window=99)
            script=RejectFirstCompletion()
            meter=MeteredClient(cfg,directory,sender=script)
            agent=SUZAgent(cfg,directory,client=meter)
            try:
                outputs=[]
                with patch('urllib.request.urlopen',side_effect=AssertionError('offline test forbids network')):
                    for step in range(4):
                        outputs.append(agent.predict('inspect desktop',{'screenshot':screenshot(step)})[1])
                        agent.record_feedback('unknown','Scripted environment returned a screenshot after the returned action.')
                self.assertEqual(outputs,[['pyautogui.click(280, 140)'],['WAIT'],
                    ['pyautogui.click(280, 140)'],['DONE']])
                snapshot=agent.bridge.call('snapshot')
                wait=next((t for t in snapshot['transitions'] if t['id']=='E2'),None)
                self.assertIsNotNone(wait,'Returned WAIT must become executed-transition evidence on F2')
                self.assertEqual((wait['before'],wait['after']),('F1','F2'))
                self.assertEqual(wait['action']['arguments']['command'],'WAIT')
                self.assertEqual(wait['receipt']['status'],'unknown')
                self.assertEqual(snapshot['evidence']['E2']['task_progress'],'unassessed')
                converter=next(c['context'] for c in script.role_calls('converter') if c['context']['frame_id']=='F2')
                self.assertEqual(list(converter['evidence']),['E2'])
                self.assertEqual(converter['evidence']['E2']['frame_ids'],['F1','F2'])
                self.assertEqual(converter['evidence']['E2']['action']['arguments']['command'],'WAIT')
                semantic_wait=next(r for r in snapshot['semanticTrace']['records'] if r['evidence_id']=='E2')
                self.assertEqual(semantic_wait['operation'],'Wait for new visual evidence after completion rejection')
                self.assertEqual(script.reviews,2)
                self.assertTrue(snapshot['review']['accepted'])
                self.assertIsNone(snapshot['review']['official_success'])
                self.assertEqual(len(agent.actions),3)
            finally:
                agent.close()


if __name__=='__main__':
    unittest.main()
