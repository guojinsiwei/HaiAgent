import argparse,base64,copy,fcntl,hashlib,importlib.util,json,os,subprocess,sys,time,traceback
from pathlib import Path
R=Path('/data/share/lizh639/zhv2-efficiency-pilot-20261110');F=Path('/data/share/lizh639/frozen-baselines-20261109');PY='/data/share/lizh639/suz-osworld20-20261023/.venv/bin/python'
def read(p):return json.loads(Path(p).read_text())
def sha(p):return hashlib.sha256(Path(p).read_bytes()).hexdigest()
def write(p,v):
 p=Path(p);p.parent.mkdir(parents=True,exist_ok=True);q=p.with_name(p.name+'.'+str(os.getpid())+'.tmp');q.write_text(json.dumps(v,ensure_ascii=False,indent=2)+'\n');q.replace(p)
def append(p,v):
 with Path(p).open('a') as f:f.write(json.dumps(v,ensure_ascii=False)+'\n');f.flush();os.fsync(f.fileno())
def stopped():return any((R/n).exists() for n in ['USER-STOP.json','MAINTENANCE-HOLD.json'])
def fixed():
 os.environ['FIXED_BASELINE_ROOT']=str(F)
 s=importlib.util.spec_from_file_location('pilot_fixed',F/'releases/v3/campaign.py');m=importlib.util.module_from_spec(s);s.loader.exec_module(m);return m
def load_variant(v):
 assert v in ['current','zhv2'];sys.path.insert(0,str(R/'sources'/v))
def verify():
 for p,h in read(R/'source-lock.json')['files'].items():assert sha(R/p)==h,p
 for p,h in read(R/'source-lock.json')['external'].items():assert sha(p)==h,p
class Client:
 live=True;model='glm-5.3-flash';reasoning_effort='low'
 def __init__(self,directory,variant,phase):
  sys.path.insert(0,str(F/'releases/v3/runtime'));from infra.runtime import MeteredClient
  self.directory=Path(directory);self.directory.mkdir(parents=True,exist_ok=True);self.failure=None;self.phase=phase
  cfg=fixed().model_config('osworld_verified','zh-'+variant,self.directory.name,self.directory)
  cfg['shared_budget']['bucket']='zhv2-pilot-20261110/'+str(self.directory.relative_to(R));write(self.directory/'model-config.json',cfg)
  self.meter=MeteredClient(cfg,self.directory)
 def complete(self,role,messages):
  from additive.protocol import decode_object
  text_bytes=0;images=[];audit=[]
  for message in messages:
   content=message['content'];items=content if isinstance(content,list) else [{'type':'text','text':content}];safe=[]
   for item in items:
    if item['type']=='text':text_bytes+=len(item['text'].encode());safe.append(item)
    elif item['type']=='image_url':
     url=item['image_url']['url'];assert url.startswith('data:image/png;base64,');h=hashlib.sha256(url.encode()).hexdigest();images.append(h);safe.append({'type':'image_hash','sha256':h})
    else:raise ValueError('unsupported model content')
   audit.append({'role':message['role'],'content':safe})
  append(self.directory/'wire-audit.jsonl',{'request':len(self.meter.calls)+1,'role':role,'phase':self.phase,'text_bytes':text_bytes,'images':images,'messages':audit})
  try:text=self.meter.complete('zh-pilot/'+self.phase+'/'+role,{'model':self.model,'messages':messages,'temperature':0,'reasoning_effort':'low','response_format':{'type':'json_object'}})
  except Exception as e:self.failure=type(e).__name__+': '+str(e);raise RuntimeError(self.failure) from e
  return decode_object(text)
 @property
 def actual_requests(self):return len(self.meter.calls)
 @property
 def cost(self):return self.meter.spent
 def close(self):
  if self.meter.shared:self.meter.shared.close()
class Adapter:
 def __init__(self,variant,instruction,out,taskid):
  from additive.agent import MinimalGUIAgent
  self.service=Client(out,variant,'solve');self.client=self.service.meter;self.config=read(R/'agent-config.json');self.native=MinimalGUIAgent(self.config,self.service,version=read(R/'version.json'),stop_requested=stopped)
  self.max_steps=50;self.stopped=None;self.system_prompt='ZH paired pilot';self.pending=None;self.instruction=instruction;self.out=Path(out);self.taskid=taskid;self.feedback='Inspect the screenshot';self.dispatched=0
 def predict(self,instruction,obs):
  from additive.agent import ResourceLimit,ProtocolFailure
  if self.pending:
   self.native.observe_result(self.pending[0],self.pending[1],obs['screenshot'],self.feedback);self.pending=None
  (self.out/f'frame-{self.dispatched:03d}.png').write_bytes(obs['screenshot'])
  try:action=self.native.next_action(self.instruction,obs['screenshot'])
  except ResourceLimit as e:self.stopped='model request limit' if 'request' in str(e) else 'wall-time limit';return '',['FAIL'],{'suz_status':self.stopped}
  except ProtocolFailure as e:
   write(self.out/'protocol-failure.json',{'error':str(e),'normal_model_failure':True});self.stopped='solver_declared_fail';return '',['FAIL'],{'suz_status':self.stopped}
  if action['type'] in ['done','fail']:
   self.stopped='solver_declared_'+action['type'];return str(action.get('answer','')),['DONE' if action['type']=='done' else 'FAIL'],{'suz_status':self.stopped}
  self.pending=(obs['screenshot'],copy.deepcopy(action));self.dispatched+=1
  return '',action.get('codes',['WAIT']),{'suz_status':None}
 def record_feedback(self,status='unknown',public_message=''):self.feedback=public_message
 def close(self):
  write(self.out/'trajectory.json',self.native.trajectory(self.taskid,self.instruction,'development',self.service.failure is None));self.service.close()
def environment(raw,out):
 import fcntl
 os.environ['FIXED_BASELINE_CASE_DIR']=str(out);sys.path.insert(0,str(R/'os_environment'))
 from cache_assets import prefetch
 from grading_cache import prepare_cache
 from environment import make_environment
 import runtime_guard
 original=runtime_guard.create_named
 def create(client,image,**kwargs):
  kwargs['labels']={**kwargs.get('labels',{}),'experiment':R.name,'case':str(out),'method':'zh-efficiency-pilot'};return original(client,image,**kwargs)
 runtime_guard.create_named=create
 locks=R/'asset-locks';locks.mkdir(exist_ok=True)
 with (locks/(raw['id']+'.lock')).open('a') as lock:fcntl.flock(lock,fcntl.LOCK_EX);prefetch(raw)
 cache=prepare_cache(R/'os_environment/assets',out/'evaluation-cache',raw['id'])
 with fixed().cold_slot('osworld_verified'):
  env=make_environment(cache);write(out/'container.json',{'id':env.provider.container.id,'name':env.provider.container.name})
  try:obs=env.reset(task_config=raw)
  except BaseException:env.close();raise
 return env,obs
def episode(v,ident):
 load_variant(v);out=R/'cases'/ident/v;assert not (out/'result.json').exists()
 m=fixed();row=next(x for x in read(R/'plan.json')['tasks'] if x['id']==ident);raw=m.task('osworld_verified',row);holder=[]
 def make(*args):a=Adapter(v,raw['instruction'],out,ident);holder.append(a);return a
 m.make_agent=make;m.os_environment=environment;m.stopped=stopped;m.run_os(row,'zh-'+v,out)
 result=read(out/'result.json');result.update(variant=v,frozen_version=read(R/'version.json')['version_id'],task_sha256=row['sha256'],no_learning_or_publishing=True)
 if holder:
  calls=list(holder[0].client.calls.values());result['settled_usage']={'requests':len(calls),'settled':sum(x['status']=='settled' for x in calls),'reserved':sum(x['status']=='reserved' for x in calls),'prompt_tokens':sum(x.get('usage',{}).get('prompt_tokens',0) for x in calls if x['status']=='settled'),'completion_tokens':sum(x.get('usage',{}).get('completion_tokens',0) for x in calls if x['status']=='settled'),'settled_cost_cny':sum(x['charge_cny'] for x in calls if x['status']=='settled')}
 write(out/'result.json',result)
def capture(v):
 load_variant(v)
 from additive.evolution import Registry,LearningFunction
 out=R/'learning'/v;out.mkdir(parents=True,exist_ok=False);cfg=read(R/'agent-config.json');reg=Registry(out/'capture-registry',cfg);parent=read(R/'version.json')
 with reg._locked():
  state=reg._read();state['versions'][parent['version_id']]=parent;state['active_version_id']=parent['version_id'];reg._write(state)
 class Capture:
  live=True;model='glm-5.3-flash';reasoning_effort='low'
  def complete(self,role,messages):write(out/(role+'-messages.json'),messages);return {'decision':'no_change','reason':'offline request capture only; no inference'}
 result=LearningFunction(cfg,reg,Capture()).learn(read(R/'learning-trajectories.json'))
 write(out/'capture.json',{'result':result,'simulated_responses':True,'real_model_calls':0,'published':False})
 assert (out/'learn_task-messages.json').exists() and (out/'learn_workflow-messages.json').exists()
def learning(v,lane):
 load_variant(v);p=R/'learning'/v/(lane+'-messages.json');out=R/'learning'/v/lane;assert not out.exists();client=Client(out,v,'learning_probe')
 try:reply=client.complete(lane,read(p));write(out/'proposal.json',{'response':reply,'published':False,'one_native_initial_request':True})
 finally:client.close()
def driver():
 assert not (R/'launch.json').exists();lock=(R/'driver.lock').open('a');fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB);plan=read(R/'plan.json')
 write(R/'launch.json',{'at':time.time(),'pid':os.getpid(),'plan_sha256':sha(R/'plan.json'),'episodes':12,'concurrency':4})
 pending=[]
 for index,row in enumerate(plan['tasks']):
  for v in (['current','zhv2'] if index%2==0 else ['zhv2','current']):pending.append((v,row['id']))
 active={};completed=[];blocked=None
 while pending or active:
  for key,(p,log) in list(active.items()):
   if p.poll() is None:continue
   log.close();path=R/'cases'/key[1]/key[0]/'result.json';result=read(path) if path.exists() else {'status':'engineering_failure','error':'worker exited without result'}
   completed.append({'variant':key[0],'task':key[1],**result})
   if result['status']!='completed':blocked=result.get('error',result['status'])
   active.pop(key)
  if not stopped() and not blocked:
   for key in list(pending):
    if len(active)>=4:break
    if sum(k[0]==key[0] for k in active)>=2:continue
    out=R/'cases'/key[1]/key[0];out.mkdir(parents=True,exist_ok=False);write(out/'execution.json',{'variant':key[0],'task':key[1],'at':time.time(),'version_sha256':sha(R/'version.json')})
    log=(out/'worker.log').open('x');p=subprocess.Popen([PY,'-u',__file__,'episode','--variant',key[0],'--task',key[1]],stdout=log,stderr=subprocess.STDOUT,stdin=subprocess.DEVNULL,start_new_session=True);write(out/'worker.json',{'pid':p.pid,'starttime':Path(f'/proc/{p.pid}/stat').read_text().split()[21]});active[key]=(p,log);pending.remove(key);time.sleep(2)
  write(R/'progress.json',{'at':time.time(),'completed':len(completed),'active_workers':[{'variant':k[0],'task':k[1],'pid':v[0].pid} for k,v in active.items()],'pending':pending,'blocked':blocked})
  if not active and (blocked or stopped()):break
  time.sleep(2)
 write(R/'completion.json',{'at':time.time(),'completed':len(completed),'pending':pending,'blocked':blocked,'original_registry_unchanged':sha(plan['original_registry'])==plan['original_registry_sha256']})
if __name__=='__main__':
 p=argparse.ArgumentParser();p.add_argument('mode',choices=['episode','capture','learning','driver']);p.add_argument('--variant');p.add_argument('--task');p.add_argument('--lane');a=p.parse_args();verify()
 if a.mode=='episode':episode(a.variant,a.task)
 elif a.mode=='capture':capture(a.variant)
 elif a.mode=='learning':learning(a.variant,a.lane)
 else:driver()
