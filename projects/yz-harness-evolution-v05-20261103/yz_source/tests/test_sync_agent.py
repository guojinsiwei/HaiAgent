import hashlib,json,tempfile,unittest
from unittest.mock import patch
from python.runtime import MeteredClient
from python.suz_agent import SUZAgent
from test_runtime import configuration
from test_five_roles import ScriptedRoles,screenshot

class SyncAgentTests(unittest.TestCase):
    def run_case(self,stale=False):
        folder=tempfile.TemporaryDirectory();self.addCleanup(folder.cleanup)
        cfg=configuration();script=ScriptedRoles();meter=MeteredClient(cfg,folder.name,sender=script)
        agent=SUZAgent(cfg,folder.name,client=meter);self.addCleanup(agent.close)
        raw=screenshot(0);meta={'source_sha256':'bad' if stale else hashlib.sha256(raw).hexdigest(),
            'visual_stable':False,'application_ready':'unverified','interruptions':[{'kind':'permission_request',
            'automatic_action':False,'next_step':'Inspect permission without blanket acceptance'}]}
        with patch('urllib.request.urlopen',side_effect=AssertionError('offline only')):
            agent.predict('inspect desktop',{'screenshot':raw,'observation_sync':meta})
        return script,meter,agent
    def test_solver_and_roles_receive_frame_linked_hint_without_extra_model_call(self):
        script,meter,agent=self.run_case()
        solver=script.role_calls('solver')[0]
        content=json.dumps(solver['payload'])
        self.assertIn('permission_request',content);self.assertIn('Never blanket',content)
        self.assertEqual(len(script.role_calls('solver')),1)
        self.assertEqual(len(meter.calls),len(script.calls))
        self.assertEqual(set(c['role'] for c in script.calls),{'converter','critic','planner','solver'})
        self.assertIn('observation_sync',script.role_calls('planner')[0]['context'])
    def test_old_popup_hint_cannot_reach_new_screenshot(self):
        script,meter,agent=self.run_case(stale=True)
        self.assertNotIn('permission_request',json.dumps(script.calls))
        self.assertIsNone(agent.observation_sync)
