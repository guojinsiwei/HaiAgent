"""Zero-model verification of the real kernel sandbox and broker contracts."""
import base64,io,json,os,sys,tempfile,time,hashlib
from pathlib import Path
from live_runtime import ROOT,SOURCE,read,write,isolated_runner,action_code
sys.path.insert(0,str(SOURCE))
from adapters.adas_gui.seeds import get_init_archive
from common.isolation import validate_candidate
from PIL import Image

def main():
 import docker
 checks={};trace=[]
 im=io.BytesIO();Image.new('RGB',(640,360),'white').save(im,format='PNG');url='data:image/png;base64,'+base64.b64encode(im.getvalue()).decode()
 observation={'screenshot':url,'width':640,'height':360,'history':[],'feedback':'sandbox fixture; not a benchmark','synthetic':True}
 inspect_results=[]
 def handler(method,params):
  trace.append(method)
  if method=='observe':
   p=read(current[0]/'sandbox.json');c=docker.from_env(timeout=30);box=c.containers.get(p['id']);box.reload();attrs=box.attrs;host=attrs['HostConfig']
   assert host['NetworkMode']=='none' and host['ReadonlyRootfs'] and host['PidsLimit']==32 and host['Memory']==512*1024*1024 and host['NanoCpus']==1_000_000_000
   assert not host['Privileged'] and not host.get('DeviceRequests') and 'ALL' in host['CapDrop'] and attrs['Config']['User']=='65534:65534'
   assert len(attrs['Mounts'])==1 and attrs['Mounts'][0]['Destination']=='/worker.py' and not attrs['Mounts'][0]['RW']
   inspect_results.append({'id':box.id,'network':'none','read_only':True,'uid':'65534:65534','cap_drop':['ALL'],'mount':'worker.py:ro','memory':host['Memory'],'pids':32})
   c.close();return observation
  if method=='llm':
   assert params.get('images')==[url]
   schema=params.get('response_schema') or {};props=schema.get('properties',{})
   if 'correct' in props:return {'correct':True,'feedback':'fixture'}
   if 'principles' in props:return {'principles':'fixture'}
   if 'choice' in props:return {'choice':'Workflow Planner'}
   return {'thinking':'fixture only','action':{'type':'finish','answer':'fixture'}}
  if method=='act':return observation
  if method=='finish':return {'finished':True}
  raise ValueError(method)
 current=[None];counts={};testroot=ROOT/'offline'/('sandbox-test-'+str(time.time_ns()));testroot.mkdir()
 for index,seed in enumerate(get_init_archive()):
  d=testroot/('sandbox-seed-'+str(index));d.mkdir(exist_ok=False);current[0]=d;trace.clear()
  result=isolated_runner(seed['code'],{'instruction':'Synthetic IPC verification only'},handler,30,d,time.monotonic)
  assert result['status']=='finished',result
  counts[seed['name']]=trace.count('llm')
  assert read(d/'sandbox-cleanup.json')['status']=='removed'
 checks['seven_seed_architectures_run_in_real_sandbox']=len(counts)==7
 assert list(counts.values())==[1,6,2,7,2,5,2],counts
 checks['upstream_role_counts_preserved']=True
 checks['actual_kernel_isolation']=len(inspect_results)==7
 for code in ['def run(task,ctx):\n open("/etc/passwd")','def run(task,ctx):\n import socket','def run(task,ctx):\n return ctx.__class__']:
  try:validate_candidate(code);raise AssertionError('unsafe candidate accepted')
  except ValueError:pass
 checks['imports_files_reflection_rejected']=True
 cases=[({'type':'click','x':10,'y':20},"pyautogui.click(10, 20, clicks=1, button='left')"),({'type':'wait','seconds':1},'time.sleep(1)'),({'type':'hotkey','keys':['ctrl','del']},"pyautogui.hotkey('ctrl', 'delete')")]
 for action,expected in cases:assert action_code(action,640,360)==expected
 for action in [{'type':'click','x':-1,'y':10},{'type':'run_code','code':'x'},{'type':'wait','seconds':999}]:
  try:action_code(action,640,360);raise AssertionError('invalid GUI action accepted')
  except ValueError:pass
 checks['pure_gui_action_boundary']=True
 assert all(checks.values())
 write(ROOT/'VERIFY-sandbox.json',{'at':time.time(),'checks':checks,'seed_model_call_counts_simulated':counts,'actual_container_inspection':inspect_results,'real_model_calls':0,'real_GUI_actions':0,'official_scores':None})
 print(json.dumps({'checks':checks,'counts':counts,'real_model_calls':0}))
if __name__=='__main__':main()
