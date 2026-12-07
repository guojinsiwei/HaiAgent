import sys,time,types,copy
from pathlib import Path
import entry
R=entry.R;entry.load_variant('with_memory')
from additive.fragments import freeze
class Fake:
 live=True;model='glm-5.3-flash';reasoning_effort='low';failure=None
 def __init__(self,*args):self.n=0;self.meter=types.SimpleNamespace(calls={},spent=0,start=time.monotonic(),config={})
 def complete(self,*args):
  self.n+=1;action={'type':'gui','code':"pyautogui.press('esc')"} if self.n==1 else {'type':'done'}
  return {'action':action,'route_verdict':'progress','route':{'hypothesis':'fixture','steps':['inspect'],'progress_signal':'fixture','abandon_when':'fixture'},'local_experiences':[]}
 def close(self):pass
entry.Client=Fake;checks={};root=R/'offline-frame-binding';root.mkdir(exist_ok=False)
for v in ['with_memory','without_memory']:
 cfg=entry.read(R/'configs'/(v+'.json'));version=entry.read(R/'initial-version.json');task=entry.read(R/'tasks.json')[0]
 for mode in ['next_frame_refresh','final_step_without_next_decision']:
  case=root/v/mode;episode=case/'episode';episode.mkdir(parents=True);entry.write(case/'execution.json',{'task':task,'config':cfg,'version':version})
  a=entry.Adapter(v,'fixture',episode,task['task_id'],cfg,version);a.predict('fixture',{'screenshot':b'before-action'});a.after_step(b'immediate-step-receipt')
  if mode=='next_frame_refresh':a.predict('fixture',{'screenshot':b'later-actual-decision-frame'})
  a.close();record,frame,previous,instruction=freeze(case,1)
  assert frame==(b'later-actual-decision-frame' if mode=='next_frame_refresh' else b'immediate-step-receipt')
  assert previous==b'before-action' and len(record['context']['transitions'])==1
  checks[v+'/'+mode]=True
entry.write(R/'VERIFY-FRAME-BINDING.json',{'passed':all(checks.values()),'checks':checks,'real_model_calls':0,'real_GUI_actions':0,'purpose':'regression for actual preflight frame-refresh hash mismatch and final-step recording'})
print(checks)
