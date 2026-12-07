import hashlib,importlib.util,json,os,py_compile,shutil,subprocess,sys,tempfile,time
from pathlib import Path
R=Path('/data/share/lizh639/adas-gui-live-20261109');F=Path('/data/share/lizh639/frozen-baselines-20261109')
sys.path.insert(0,str(R))
from live_runtime import LiveModel,ADASAgent,read,write,action_code
def sha(p):return hashlib.sha256(Path(p).read_bytes()).hexdigest()
assert not (R/'launch.json').exists()
checks={}
assert '51 passed, 10 subtests passed' in (R/'offline/original-tests.log').read_text();checks['original_51_tests']=True
assert all(read(R/'VERIFY-sandbox.json')['checks'].values());checks['seven_real_kernel_sandboxes']=True
for b in ['osworld_verified','webarena_verified']:
 v=read(R/'preflight'/b/'preflight.json');assert v['passed'] and v['model_requests']==0 and v['sandbox_removed'];checks[b+'_native_gui_official_score']=True
class Meter:
 calls={1:{'usage':{'prompt_tokens':1,'completion_tokens':1},'charge_cny':0}}
 def __init__(self):self.payload=None
 def complete(self,role,payload):self.payload=payload;return '{"action":{"type":"finish"}}'
model=LiveModel.__new__(LiveModel);model.records=[];model.phase='test';model.meter=Meter()
messages=[{'role':'user','content':'test'}]
assert model.complete('test',messages,response_schema={'type':'object'})['action']['type']=='finish'
assert model.meter.payload['model']=='glm-5.3-flash' and model.meter.payload['reasoning_effort']=='low' and model.meter.payload['response_format']=={'type':'json_object'}
assert messages==[{'role':'user','content':'test'}];checks['production_model_contract_zero_paid_calls']=True
for bad_messages,images in [([{'role':'user','content':[{'type':'image_url','image_url':{'url':'https://example.com'}}]}],None),(messages,['https://example.com/image.png'])]:
 try:model.complete('test',bad_messages,images=images);raise AssertionError('external image injection accepted')
 except ValueError:pass
checks['external_image_urls_rejected']=True
assert action_code({'type':'click','x':.5,'y':.5},640,360)=="pyautogui.click(320, 180, clicks=1, button='left')"
assert action_code({'type':'wait','seconds':60},640,360)=='time.sleep(30)\ntime.sleep(30)';checks['common_gui_coordinates_waits']=True
for p,h in read(R/'ORIGINAL-SOURCE-VERIFY.json')['files'].items():assert sha(R/'source'/p)==h,p
checks['peer_source_unchanged']=True
release=R/'releases/v1';release.mkdir(parents=True,exist_ok=False)
for name in ['live_runtime.py','adas_live.py']:shutil.copyfile(R/name,release/name);py_compile.compile(str(release/name),doraise=True)
files={}
for folder in ['source/common','source/adapters','source/configs','releases/v1','os_environment','plans']:
 for p in (R/folder).rglob('*'):
  if p.is_file() and p.suffix in ['.py','.json'] and not any(x in p.parts for x in ['__pycache__','OSWorld','vm','assets']):files[str(p.relative_to(R))]=sha(p)
for name in ['config.json','source/upstream-lock.json','source/requirements.lock']:files[name]=sha(R/name)
external={}
for rel in ['releases/v3/campaign.py','releases/v3/runtime/infra/runtime.py','releases/v3/runtime/infra/request_gate.py','releases/v3/runtime/infra/shared_budget.py','releases/v3/runtime/infra/provider_pause.py',
 'formal_web_host.py','formal_college_web.py','college_web_networks.py','os_environment/runtime_guard.py',
 'releases/v3/web-bundle/tools/cloud_formal_web_worker.py','releases/v3/web-bundle/tools/college_browser_entry.py',
 'releases/v3/web-bundle/formal-web/verified_browser.py','releases/v3/web-bundle/formal-web/action_bridge.py']:
 external[str(F/rel)]=sha(F/rel)
for b in ['osworld_verified','webarena_verified']:external[str(F/'splits'/b/'manifest.json')]=sha(F/'splits'/b/'manifest.json')
write(R/'source-lock.json',{'at':time.time(),'release':'v1','files':files,'external_files':external,'original_peer_source_unchanged':True})
write(R/'preflight.json',{'at':time.time(),'passed':all(checks.values()),'checks':checks,'real_model_calls':0,'diagnostic_GUI_actions':2,'source_lock_sha256':sha(R/'source-lock.json')})
write(R/'DEPLOYMENT.json',{'at':time.time(),'state':'ready_for_authorized_launch','entry':str(release/'adas_live.py'),'original_source':str(Path('/data/share/lizh639/adas-gui-reproduction-20261109')),
 'protocol':read(R/'config.json'),'preflight':read(R/'preflight.json'),'AFlow':'not present in peer reproduction; not launched'})
print(json.dumps({'state':'ready','checks':checks,'source_files':len(files),'external_files':len(external),'paid_model_calls':0}))
