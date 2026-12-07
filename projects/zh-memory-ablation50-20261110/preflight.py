import sys,copy,time,math
from pathlib import Path
import entry
variant=sys.argv[1];entry.load_variant(variant);R=entry.R
from additive.fragments import freeze
real=entry.Client
class DiagnosticClient(real):
 def __init__(self,*args):super().__init__(*args);self.fake_calls=0
 def complete(self,role,messages):
  self.fake_calls+=1;assert role=='solver'
  action={'type':'gui','code':"pyautogui.press('esc')"} if self.fake_calls==1 else {'type':'done'}
  return {'action':action,'route_verdict':'progress','route':{'hypothesis':'zero-model GUI diagnostic','steps':['inspect initial state'],'progress_signal':'native screenshot','abandon_when':'diagnostic complete'},'local_experiences':[]}
entry.Client=DiagnosticClient
task=entry.read(R/'tasks.json')[0];cfg=entry.read(R/'configs'/(variant+'.json'));version=entry.read(R/'initial-version.json');case=R/'preflight-v2'/variant;case.mkdir(parents=True,exist_ok=False)
entry.write(case/'execution.json',{'at':time.time(),'variant':variant,'task':task,'config':cfg,'config_sha256':entry.sha(R/'configs'/(variant+'.json')),'version':version,'diagnostic_only':True,'official_experiment_result':False})
entry.episode(case/'execution.json');result=entry.read(case/'episode/result.json');assert result['status']=='completed' and result['model_requests']==0 and 0<=result['official_score']<=1
record,frame,previous,instruction=freeze(case,1);assert record['context']['transitions'] and previous and frame
entry.write(case/'preflight.json',{'at':time.time(),'passed':True,'real_model_calls':0,'diagnostic_GUI_actions':result['gui_actions'],'official_score':result['official_score'],'not_counted_as_training_or_test':True,'real_frame_transition_and_prefix_replay_verified':True,'frame_sha256':record['frame_sha256'],'version_id':version['version_id']})
print(variant,entry.read(case/'preflight.json'))
