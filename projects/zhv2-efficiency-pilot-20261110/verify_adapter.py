import sys,time,io,copy
from pathlib import Path
from PIL import Image
import pilot
variant=sys.argv[1];pilot.load_variant(variant);out=pilot.R/'offline-adapter'/variant;out.mkdir(parents=True,exist_ok=False)
trace=[]
class Fake:
 live=True;model='glm-5.3-flash';reasoning_effort='low';failure=None
 def __init__(self,*a):
  self.meter=self;self.spent=0;self.start=time.monotonic();self.calls={};self.config={};self.shared=None
 def complete(self,role,messages):
  trace.append({'role':role,'images':sum(x['type']=='image_url' for m in messages if isinstance(m['content'],list) for x in m['content'])})
  if role=='solver':return {'action':{'type':'gui','code':"pyautogui.press('esc')"},'route_verdict':'progress','route':{'hypothesis':'fixture','steps':['fixture'],'progress_signal':'fixture','abandon_when':'fixture'},'local_experiences':[]}
  if role=='monitor':return {'verdict':'progress','reason':'fixture'}
  if role=='planner':return {'hypothesis':'fixture','steps':['fixture'],'progress_signal':'fixture','abandon_when':'fixture'}
  if role=='converter':return {'app':'fixture','surface':'fixture','facts':[],'unknowns':[]}
  if role=='remember':return {'records':[]}
  raise ValueError(role)
 def close(self):pass
pilot.Client=Fake
image=io.BytesIO();Image.new('RGB',(1920,1080),'white').save(image,format='PNG');obs={'screenshot':image.getvalue()}
a=pilot.Adapter(variant,'Offline simulated adapter verification',out,'fixture')
x=a.predict('fixture',obs);y=a.predict('fixture',obs);a.close()
assert x[1]==y[1]==["pyautogui.press('esc')"]
assert len(trace)==8 and [x['role'] for x in trace]==['solver','monitor','monitor','solver']*2
images=sum(x['images'] for x in trace);assert images==(10 if variant=='current' else 8)
pilot.write(out/'verification.json',{'passed':True,'simulated_role_calls':len(trace),'image_blocks':images,'real_model_calls':0,'real_GUI_actions':0,'trace':trace,'frozen_graph':pilot.read(pilot.R/'version.json')['version_id']})
print(variant,'adapter passed',images)
