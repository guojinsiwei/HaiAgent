"""Native Graph admission must supersede the legacy same-frame cache."""
import tempfile,unittest
from test_main_workflow_native import MainWorkflowNativeTests,TEMP
from test_hld_critic import HldScript

class RoleCacheTests(MainWorkflowNativeTests):
 def test_native_admitted_role_ignores_stale_legacy_frame_cache(self):
  with tempfile.TemporaryDirectory(dir=TEMP) as directory:
   script=HldScript();agent,_=self.agent(directory,script)
   native=agent._role;injected=[]
   def role(name,stage=None,*,_workflow=None):
    if name=='converter' and not injected:
     context=agent.bridge.call('context',role=name,stage=stage)
     active=context['payload'].get('verification',{}).get('active_check') or {}
     agent.failed_role_frames.add((name,stage,context['payload']['frame_id'],active.get('id')))
     injected.append(True)
    return native(name,stage,_workflow=_workflow)
   agent._role=role
   answer=self.step(agent)
   self.assertEqual(answer[1],['pyautogui.click(280, 140)'])
   self.assertEqual(injected,[True])
   state=agent.bridge.call('snapshot')
   self.assertEqual(state['mainWorkflowExecution']['status'],'waiting_observation')
   self.assertTrue(any(e['type']=='role_applied' and e['role']=='converter' for e in state['events']))

if __name__=='__main__':unittest.main()
