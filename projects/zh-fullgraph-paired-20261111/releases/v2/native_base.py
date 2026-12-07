import argparse,base64,copy,fcntl,hashlib,importlib.util,json,os,subprocess,sys,time,traceback
from pathlib import Path
R=Path(os.environ['ZH_BATCH_ROOT']);BENCH=R.name;F=Path('/data/share/lizh639/frozen-baselines-20261109');PY='/data/share/lizh639/suz-osworld20-20261023/.venv/bin/python'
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
 assert v in ['with_memory','without_memory'];sys.path.insert(0,str(Path(__file__).resolve().parent/'source'))
def verify():
 for p,h in read(R/'source-lock.json')['files'].items():assert sha(R/p)==h,p
 for p,h in read(R/'source-lock.json')['external'].items():assert sha(p)==h,p
class Client:
 live=True;model='glm-5.3-flash';reasoning_effort='low'
 def __init__(self,directory,variant,phase):
  sys.path.insert(0,str(F/'releases/v3/runtime'));from infra.runtime import MeteredClient
  self.variant=variant;self.directory=Path(directory);self.directory.mkdir(parents=True,exist_ok=True);self.failure=None;self.phase=phase
  jobfile=self.directory.parent/'execution.json'
  identity=read(jobfile)['task']['task_id'] if jobfile.exists() else 'meta:'+str(self.directory.relative_to(R))
  cfg=fixed().model_config(BENCH,'zh-'+variant,identity,self.directory)
  cfg['shared_budget']['bucket']=R.parent.parent.name+'/'+R.parent.name+'/'+BENCH+'/'+str(self.directory.relative_to(R));write(self.directory/'model-config.json',cfg)
  self.meter=MeteredClient(cfg,self.directory)
 def complete(self,role,messages):
  from additive.protocol import decode_object
  if self.failure:raise RuntimeError('Previous engineering failure retained; no further dispatch from this client')
  if self.variant=='without_memory' and role.startswith('learn_task'):raise AssertionError('task-memory learning disabled')
  text_bytes=0;images=[];audit=[]
  for message in messages:
   content=message['content'];items=content if isinstance(content,list) else [{'type':'text','text':content}];safe=[]
   for item in items:
    if item['type']=='text':
     if self.variant=='without_memory' and message['role']=='user':
      try:payload=json.loads(item['text'])
      except ValueError:payload=None
      if isinstance(payload,dict) and 'cross_task_experiences' in payload:raise AssertionError('task-memory prompt leakage')
     text_bytes+=len(item['text'].encode());safe.append(item)
    elif item['type']=='image_url':
     url=item['image_url']['url'];assert url.startswith('data:image/png;base64,');h=hashlib.sha256(url.encode()).hexdigest();images.append(h);safe.append({'type':'image_hash','sha256':h})
    else:raise ValueError('unsupported model content')
   audit.append({'role':message['role'],'content':safe})
  append(self.directory/'wire-audit.jsonl',{'request':len(self.meter.calls)+1,'role':role,'phase':self.phase,'text_bytes':text_bytes,'images':images,'messages':audit})
  try:text=self.meter.complete('zh-memory50/'+self.phase+'/'+role,{'model':self.model,'messages':messages,'temperature':0,'reasoning_effort':'low','response_format':{'type':'json_object'}})
  except Exception as e:
   self.failure=type(e).__name__+': '+str(e)
   if self.phase!='solve':write(R/'arms'/self.variant/'ENGINEERING-HOLD.json',{'at':time.time(),'error':self.failure,'phase':self.phase,'case':str(self.directory)})
   raise RuntimeError(self.failure) from e
  return decode_object(text)
 @property
 def actual_requests(self):return len(self.meter.calls)
 @property
 def cost(self):return self.meter.spent
 def close(self):
  if self.meter.shared:self.meter.shared.close()
class Adapter:
 def __init__(self,variant,instruction,out,taskid,config,version):
  from additive.agent import MinimalGUIAgent
  self.service=Client(out,variant,'solve');self.client=self.service.meter;self.config=config;self.native=MinimalGUIAgent(config,self.service,version=version,stop_requested=stopped)
  if variant=='without_memory':assert not self.native.features['task_memory'] and not version['task_experiences']
  self.max_steps=50;self.stopped=None;self.system_prompt='ZH memory-only online ablation';self.pending=None;self.receipt_image=None;self.instruction=instruction;self.out=Path(out);self.taskid=taskid;self.feedback='Execution receipt; inspect screenshot';self.dispatched=0
 def after_step(self,after):
  self.receipt_image=after
  (self.out/f'dispatch-receipt-{self.dispatched:03d}.png').write_bytes(after)
 def predict(self,instruction,obs):
  from additive.agent import ResourceLimit,ProtocolFailure
  if self.pending is not None:
   if self.receipt_image is not None:
    before,action=self.pending;self.native.observe_result(before,action,obs['screenshot'],self.feedback)
   else:self.native.last_error='Previous proposed GUI action was not dispatched; '+self.feedback
   self.pending=None;self.receipt_image=None
  (self.out/f'frame-{self.dispatched:03d}.png').write_bytes(obs['screenshot'])
  try:action=self.native.next_action(self.instruction,obs['screenshot'])
  except ResourceLimit as e:self.stopped='model request limit' if 'request' in str(e) else 'wall-time limit';return '',['FAIL'],{'suz_status':self.stopped}
  except ProtocolFailure as e:
   write(self.out/'protocol-failure.json',{'error':str(e),'category':'protocol_failure','submitted_fail':False})
   self.stopped='protocol_failure'
   raise RuntimeError('protocol_failure: '+str(e)) from e
  if action['type']=='fail':raise RuntimeError('forbidden_voluntary_abandonment')
  if action['type'] in ['done','fail']:
   self.stopped='solver_declared_'+action['type'];return str(action.get('answer','')),['DONE' if action['type']=='done' else 'FAIL'],{'suz_status':self.stopped}
  self.pending=(obs['screenshot'],copy.deepcopy(action));self.dispatched+=1
  return '',action.get('codes',['WAIT']),{'suz_status':None}
 def record_feedback(self,status='unknown',public_message=''):
  self.feedback=public_message
 def close(self):
  if self.pending is not None and self.receipt_image is not None:
   before,action=self.pending;self.native.observe_result(before,action,self.receipt_image,self.feedback)
   (self.out/f'frame-{self.dispatched:03d}.png').write_bytes(self.receipt_image);self.pending=None;self.receipt_image=None
  write(self.out/'trajectory.json',self.native.trajectory(self.taskid,self.instruction,'train',self.service.failure is None and not stopped()));self.service.close()

def environment(raw,out,holder):
 import fcntl
 os.environ['FIXED_BASELINE_CASE_DIR']=str(out);sys.path.insert(0,str(R/'os_environment'))
 from cache_assets import prefetch
 from grading_cache import prepare_cache
 from environment import make_environment
 import runtime_guard
 original=runtime_guard.create_named
 def create(client,image,**kwargs):
  kwargs['labels']={**kwargs.get('labels',{}),'experiment':R.name,'case':str(out),'method':'zh-memory50'};return original(client,image,**kwargs)
 runtime_guard.create_named=create
 locks=R/'asset-locks';locks.mkdir(exist_ok=True)
 with (locks/(raw['id']+'.lock')).open('a') as lock:fcntl.flock(lock,fcntl.LOCK_EX);prefetch(raw)
 cache=prepare_cache(R/'os_environment/assets',out/'evaluation-cache',raw['id'])
 with fixed().cold_slot('osworld_verified'):
  env=make_environment(cache);write(out/'container.json',{'id':env.provider.container.id,'name':env.provider.container.name})
  try:obs=env.reset(task_config=raw)
  except BaseException:env.close();raise
 class TrackingEnvironment:
  def __getattr__(self,name):return getattr(env,name)
  def step(self,*args,**kwargs):
   result=env.step(*args,**kwargs)
   if holder and holder[0].pending is not None:holder[0].after_step(result[0]['screenshot'])
   return result
 return TrackingEnvironment(),obs
def episode(jobpath):
 job=read(jobpath);variant=job['variant'];load_variant(variant);case=Path(jobpath).parent;out=case/'episode';out.mkdir(exist_ok=False)
 from additive.manifest import check_task,task_record
 check_task(job['config'],job['task']);assert sha(R/'configs'/(variant+'.json'))==job['config_sha256']
 m=fixed();row=next(x for x in read(R/'plan.json')['rows'] if x['id']==job['task']['task_id']);raw=m.task('osworld_verified',row);assert raw==job['task']['environment_task'];holder=[]
 def make(*args):a=Adapter(variant,raw['instruction'],out,row['id'],job['config'],job['version']);holder.append(a);return a
 m.make_agent=make;m.os_environment=lambda raw,out:environment(raw,out,holder);m.stopped=stopped;m.run_os(row,'zh-'+variant,out)
 result=read(out/'result.json');valid=result['status']=='completed' and isinstance(result.get('official_score'),(int,float))
 result.update(variant=variant,task_id=job['task']['task_id'],split='train',version_id=job['version']['version_id'],actions=result.get('gui_actions',0),cost=result.get('actual_cost_cny',0),task_sha256=task_record(job['task'])['task_sha256'])
 if holder:
  calls=list(holder[0].client.calls.values());result['usage']={'requests':len(calls),'settled':sum(x['status']=='settled' for x in calls),'reserved':sum(x['status']=='reserved' for x in calls),'prompt_tokens':sum(x.get('usage',{}).get('prompt_tokens',0) for x in calls if x['status']=='settled'),'completion_tokens':sum(x.get('usage',{}).get('completion_tokens',0) for x in calls if x['status']=='settled'),'settled_cost_cny':sum(x['charge_cny'] for x in calls if x['status']=='settled')}
  trajectory=read(out/'trajectory.json');trajectory['completed']=valid
  if valid:trajectory.update(official_score=result['official_score'],outcome_status=result['status'],task_sha256=result['task_sha256'])
  write(out/'trajectory.json',trajectory)
 write(out/'result.json',result);write(case/'completion.json',{'at':time.time(),'status':result['status'],'score':result.get('official_score'),'version_id':result['version_id']})

class Factory:
 live=True
 def __init__(self,variant):self.variant=variant
 def __call__(self,directory,purpose):
  if (R/'arms'/self.variant/'ENGINEERING-HOLD.json').exists():raise RuntimeError('Prior learning or validation engineering failure retained; no new dispatch')
  return Client(directory,self.variant,purpose)
class NoGUI:
 live=True
 def __call__(self,*args):raise AssertionError('Fragment validation must never construct or advance a GUI')

def checkpoint(variant,root,config,registry,batch,evaluator,index):
 from additive.evolution import LearningFunction
 d=root/f'update-{index:04d}';d.mkdir(exist_ok=False);client=Factory(variant)(d/'model','learning');learner=LearningFunction(config,registry,client,stop_requested=stopped)
 write(d/'launch.json',{'at':time.time(),'parent':registry.current()['version_id'],'batch':[x['task_id'] for x in batch]})
 try:update=learner.learn(batch)
 finally:client.close()
 write(d/'proposal-summary.json',update)
 if client.failure:raise RuntimeError(client.failure)
 update['evaluations']=[]
 ids=[update['lanes'][lane]['candidate_id'] for lane in ['workflow','task'] if update['lanes'].get(lane,{}).get('candidate_id')]
 ids.extend(cid for cid in learner.pending_evaluations() if cid not in ids)
 for cid in ids:
  if stopped():raise RuntimeError('User stop at publication boundary')
  verdict=learner.evaluate(cid,evaluator)
  if (root/'ENGINEERING-HOLD.json').exists():write(d/'interrupted-verdict.json',verdict);raise RuntimeError('Fragment model service failed; retained without replay')
  if verdict['status']=='stale_parent':
   rebased=learner.rebase(cid)
   if rebased.get('status')=='proposed' and rebased.get('candidate_id')!=cid:verdict=learner.evaluate(rebased['candidate_id'],evaluator)
   else:verdict=rebased
  update['evaluations'].append(verdict);write(d/'summary.json',update)
  if (root/'ENGINEERING-HOLD.json').exists():raise RuntimeError('Rebased fragment model service failed; retained without replay')
 if variant=='without_memory':assert not registry.current()['task_experiences'] and 'task' not in update['lanes']
 update['active_version_id']=registry.current()['version_id'];write(d/'summary.json',update);return update

def group(variant):
 load_variant(variant)
 from additive.evolution import Registry
 from additive.fragments import FragmentEvaluator
 root=R/'arms'/variant;config=read(R/'configs'/(variant+'.json'));tasks=read(R/'tasks.json');registry=Registry(root/'train/registry',config)
 lock=(root/'coordinator.lock').open('a');fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB);assert not (root/'launch.json').exists(),'Existing group preserved; no automatic replay'
 initial=read(R/'initial-version.json');assert registry.current()==initial
 write(root/'launch.json',{'at':time.time(),'pid':os.getpid(),'initial_version_id':initial['version_id'],'initial_graph':initial['graph'],'initial_task_experiences':0,'learning_every':4,'concurrency':4})
 evaluator=FragmentEvaluator(config,[],root/'fragment-evaluation',Factory(variant),NoGUI(),stop_requested=stopped)
 results=[];updates=[];batch=[];blocked=None;index=0
 def status(active,stage):write(root/'status.json',{'at':time.time(),'variant':variant,'stage':stage,'completed':len(results),'successes':sum(x.get('official_score')==1 for x in results if x['status']=='completed'),'valid':sum(x['status']=='completed' for x in results),'results':results,'updates':updates,'active':active,'unstarted':50-index,'pending_training_task_ids':[x['task_id'] for x in batch],'active_version_id':registry.current()['version_id'],'graph':registry.current()['graph'],'task_experiences':len(registry.current()['task_experiences']),'blocked':blocked})
 try:
  while index<len(tasks) and not stopped() and not blocked:
   n=min(4-len(batch),len(tasks)-index,4);version=registry.current();jobs=[]
   if variant=='without_memory':assert not version['task_experiences']
   for pos in range(index,index+n):
    case=root/'train'/f'task-{pos+1:04d}';case.mkdir(exist_ok=False)
    write(case/'execution.json',{'at':time.time(),'variant':variant,'position':pos+1,'task':tasks[pos],'config':config,'config_sha256':sha(R/'configs'/(variant+'.json')),'version':version})
    log=(case/'worker.log').open('x');p=subprocess.Popen([PY,'-u',__file__,'episode','--job',str(case/'execution.json')],stdout=log,stderr=subprocess.STDOUT,stdin=subprocess.DEVNULL,start_new_session=True)
    write(case/'worker.json',{'pid':p.pid,'starttime':Path(f'/proc/{p.pid}/stat').read_text().split()[21]});jobs.append((pos,p,log,case));index+=1;time.sleep(2)
   while any(p.poll() is None for _,p,_,_ in jobs):
    status([{'task':tasks[pos]['task_id'],'pid':p.pid} for pos,p,_,_ in jobs if p.poll() is None],'solve_wave');time.sleep(2)
   for pos,p,log,case in jobs:
    log.close();path=case/'episode/result.json';result=read(path) if path.exists() else {'task_id':tasks[pos]['task_id'],'status':'engineering_failure','official_score':None,'error':'worker exited without result','version_id':version['version_id']}
    results.append(result)
    if result['status']=='completed' and isinstance(result.get('official_score'),(int,float)):batch.append(read(case/'episode/trajectory.json'))
    else:blocked=result.get('error',result['status'])
   status([],'post_wave')
   if blocked or stopped():break
   if len(batch)==4:
    status([],'learning_and_fragment_validation');update=checkpoint(variant,root,config,registry,batch,evaluator,index);updates.append(update);batch=[];status([],'checkpoint_complete')
  status([],'blocked' if blocked else 'paused' if stopped() else 'completed')
 except BaseException as e:
  blocked=type(e).__name__+': '+str(e);write(root/'failure.json',{'at':time.time(),'traceback':traceback.format_exc()});status([],'blocked')
 write(root/'completion.json',{'at':time.time(),'completed':len(results),'valid':sum(x['status']=='completed' for x in results),'unstarted':50-index,'blocked':blocked,'active_version_id':registry.current()['version_id'],'pending_training_task_ids':[x['task_id'] for x in batch],'publication_policy':'local_executable_trial; no task-quality claim'})

def driver():
 assert read(R/'VERIFY.json')['passed'];assert not (R/'launch.json').exists();lock=(R/'driver.lock').open('a');fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB);children={}
 for variant in ['with_memory','without_memory']:
  log=(R/(variant+'.log')).open('x');p=subprocess.Popen([PY,'-u',__file__,'group','--variant',variant],stdout=log,stderr=subprocess.STDOUT,stdin=subprocess.DEVNULL,start_new_session=True);log.close();children[variant]=p
 write(R/'launch.json',{'at':time.time(),'pid':os.getpid(),'groups':{v:p.pid for v,p in children.items()},'source_lock_sha256':sha(R/'source-lock.json'),'tasks_per_group':50,'total_tasks':100,'per_group_concurrency':4})
 while any(p.poll() is None for p in children.values()):
  write(R/'driver-status.json',{'at':time.time(),'groups':{v:{'pid':p.pid,'exit_code':p.poll()} for v,p in children.items()}});time.sleep(3)
 write(R/'completion.json',{'at':time.time(),'groups':{v:read(R/'arms'/v/'completion.json') if (R/'arms'/v/'completion.json').exists() else {'error':'coordinator exited without completion'} for v in children}})
if __name__=='__main__':
 p=argparse.ArgumentParser();p.add_argument('mode',choices=['episode','group','driver']);p.add_argument('--variant');p.add_argument('--job');a=p.parse_args();verify()
 if a.mode=='episode':episode(a.job)
 elif a.mode=='group':group(a.variant)
 else:driver()
