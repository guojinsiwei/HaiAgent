import base64,io,json,time
from live_runtime import ROOT,SOURCE,isolated_runner,read,write,validate_candidate,action_code
from adapters.aflow_gui.fixtures import graph,PROMPT
from PIL import Image
import docker

checks={};evidence=[];out=ROOT/'offline'/'production-sandbox';out.mkdir()
image=io.BytesIO();Image.new('RGB',(1920,1080),'white').save(image,format='PNG')
url='data:image/png;base64,'+base64.b64encode(image.getvalue()).decode()
obs={'screenshot':url,'width':1920,'height':1080,'history':[],'feedback':'synthetic verification fixture'}
calls=[]
def handler(method,args):
 calls.append(method)
 if method=='observe':
  c=docker.from_env();box=c.containers.get(read(out/'sandbox.json')['id']);box.reload();a=box.attrs;h=a['HostConfig']
  assert h['NetworkMode']=='none' and h['ReadonlyRootfs'] and h['PidsLimit']==32 and h['Memory']==512*1024**2
  assert h['CapDrop']==['ALL'] and not h.get('DeviceRequests') and not h['Privileged']
  assert a['Config']['User']=='65534:65534' and len(a['Mounts'])==1 and not a['Mounts'][0]['RW']
  evidence.append({'id':box.id,'network':'none','read_only':True,'cpu':h['NanoCpus'],'memory':h['Memory'],'pids':h['PidsLimit'],'mounts':[m['Destination'] for m in a['Mounts']]});c.close();return obs
 if method=='llm':
  assert args['images']==[url];return {'type':'click','x':1500,'y':900} if calls.count('llm')==1 else {'type':'finish','answer':'verification'}
 if method=='act':assert args['action']['x']==1500;return {'feedback':'executed fixture','observation':obs}
 if method=='finish':return {'finished':True}
 raise ValueError(method)
code=json.dumps({'graph':graph(3),'prompt':PROMPT})
assert isolated_runner(code,{'instruction':'Synthetic verification only'},handler,30,out,time.monotonic)['status']=='finished'
checks['original_async_workflow_rpc']=calls==['observe','llm','act','llm','finish']
checks['real_kernel_sandbox']=len(evidence)==1
checks['sandbox_removed']=read(out/'sandbox-cleanup.json')['status']=='removed'
for bad in ['import socket\nclass Workflow: pass','class Workflow:\n def run(self): return open("/etc/passwd")','class Workflow:\n def run(self): return self.__class__']:
 try:validate_candidate(json.dumps({'graph':bad,'prompt':''}));raise AssertionError('unsafe source accepted')
 except ValueError:pass
checks['unsafe_source_rejected']=True
assert action_code({'type':'click','x':1500,'y':900},1920,1080).startswith('pyautogui.click(1500, 900')
checks['native_full_resolution_coordinates']=True
assert all(checks.values())
write(ROOT/'VERIFY-sandbox.json',{'at':time.time(),'checks':checks,'inspection':evidence,'model_calls_real':0,'GUI_actions_real':0})
print(checks)
