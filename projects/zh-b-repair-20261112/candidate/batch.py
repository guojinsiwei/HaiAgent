"""Independent no-task-memory ZH: train-only graph evolution then frozen test."""
import os,sys,json,time,hashlib,subprocess,fcntl,importlib.util,copy,traceback,argparse,ast
from pathlib import Path
ROOT=Path(os.environ['ZH_PAIR_ARM_ROOT']);SHARED=ROOT.parent;F=SHARED.parent/'frozen-baselines-20261109'
RELEASE=Path(__file__).resolve().parent
W=SHARED.parent/'server-experiment-patrol-20261110';PY=SHARED.parent/'suz-osworld20-20261023/.venv/bin/python'
os.environ['PATH']='/data/share/lizh639/gui-seed-selection-20261030/environments/osworld/yz/.venv/bin:'+os.environ['PATH']
sys.path.insert(0,str(W));import shared_pool as pool
def read(p):return json.loads(Path(p).read_text())
def sha(p):return hashlib.sha256(Path(p).read_bytes()).hexdigest()
def write(p,v):pool.write(Path(p),v)
def setup(bench):
 global R,base,config
 R=ROOT/bench;os.environ['ZH_BATCH_ROOT']=str(R)
 spec=importlib.util.spec_from_file_location('zh_batch_native_base',RELEASE/'native_base.py');base=importlib.util.module_from_spec(spec);sys.modules[spec.name]=base;spec.loader.exec_module(base)
 base.load_variant('without_memory');config=read(R/'configs/without_memory.json')
 assert not config['features']['task_memory']
 def fixed():
  m=base.fixed_original();m.stopped=stop;m.cold_slot=lambda b:pool.cold_slot(b,'without_memory',stop);return m
 base.fixed_original=base.fixed;base.fixed=fixed;base.stopped=stop
 from full_adapter import install
 install(base,bench)
 return base
def stop():
 return any((root/name).exists() for root in (SHARED,ROOT,R,F) for name in ('USER-STOP.json','MAINTENANCE-HOLD.json'))
def verify():
 for rel,h in read(RELEASE/'source-lock.json')['files'].items():assert sha(RELEASE/rel)==h,rel
def web_answer(text):
 try:value=json.loads(text)
 except (ValueError,TypeError):
  try:value=ast.literal_eval(text)
  except (ValueError,SyntaxError,TypeError):return text
 return 'FINAL_ANSWER_JSON: '+json.dumps(value,ensure_ascii=False) if isinstance(value,dict) else text
def episode(jobfile):
 job=read(jobfile);bench=job['benchmark'];setup(bench);verify()
 from additive.manifest import check_task,task_record
 check_task(config,job['task']);assert job['config_sha256']==sha(R/'configs/without_memory.json')
 assert not job['version']['task_experiences'];case=Path(jobfile).parent;out=case/'episode';out.mkdir(exist_ok=False)
 m=base.fixed();row=next(x for x in read(R/'plan.json')['rows'] if x['id']==job['task']['task_id']);raw=m.task(bench,row);assert raw==job['task']['environment_task'];holder=[]
 def make(*args):
  a=base.Adapter('without_memory',job['task']['instruction'],out,row['id'],config,job['version']);holder.append(a);return a
 m.make_agent=make
 if bench=='osworld_verified':
  m.os_environment=lambda raw,out:base.environment(raw,out,holder);m.run_os(row,'zh-no-task-memory',out)
 else:
  for initialization_attempt in range(3):
   m.web_run(row,'zh-no-task-memory',out)
   attempt_result=read(out/'result.json')
   if attempt_result.get('status')!='engineering_failure' or initialization_attempt==2 or stop():break
   cleanup=read(out/'cleanup.json') if (out/'cleanup.json').exists() else {}
   if attempt_result.get('model_requests')!=0 or attempt_result.get('gui_actions',0)!=0:break
   if (out/'model-responses.jsonl').exists() or (out/'cost-ledger.jsonl').exists():break
   if cleanup.get('all_owned_containers_removed') is not True or cleanup.get('errors'):break
   out.rename(case/('initialization-attempt-'+str(initialization_attempt)))
   out.mkdir()
   holder.clear()
   time.sleep(5)
 result=read(out/'result.json')
 if (out/'adapter-close-error.json').exists():result.update(status='engineering_failure',error=read(out/'adapter-close-error.json')['error'])
 valid=result['status']=='completed' and isinstance(result.get('official_score'),(int,float))
 result.update(task_id=job['task']['task_id'],benchmark=bench,split=job['task']['split'],version_id=job['version']['version_id'],task_sha256=task_record(job['task'])['task_sha256'],cross_task_memory=False)
 if (out/'trajectory.json').exists():
  t=read(out/'trajectory.json');t.update(split=job['task']['split'],completed=valid,official_score=result.get('official_score'),outcome_status=result['status'],task_sha256=result['task_sha256']);write(out/'trajectory.json',t)
 write(out/'result.json',result);write(case/'completion.json',{'at':time.time(),'status':result['status'],'score':result.get('official_score'),'version_id':result['version_id']})
def dependency(task):
 raw=task['environment_task']
 if R.name=='webarena_verified' and not set(raw['sites'])<={'shopping','shopping_admin','reddit','gitlab'}:return 'site_not_ready'
 if R.name=='osworld_verified':
  if any('googledrive' in s.get('type','').lower() for s in raw.get('config',[])):return 'official_GoogleDrive_credentials_unavailable'
  if task['task_id'] in ('69acbb55-d945-4927-a87b-8480e1a5bb7e','873cafdd-a581-47f6-8b33-b9696ddb7b05'):return 'Scholar_network_preflight_unavailable'
 return None
def restore_progress(root,tasks,progress,resolved=None):
 """Reconcile retained terminal cases once, in original dispatch order."""
 results=list(progress['results']);done={r['task_id'] for r in results};resolved=resolved or {}
 phase=progress['phase'];batch=[];blocked=progress.get('blocked')
 for tid in progress.get('pending_learning',[]):
  batch.append(read(root/'cases/evolution'/tid/'episode/trajectory.json'))
 for active in progress.get('active',[]):
  pid=Path('/proc',str(active['pid']),'stat')
  if pid.exists():assert pid.read_text().rsplit(')',1)[1].split()[0] in ('Z','X'),'Retained worker still active'
  assert active['task'] not in done,'Duplicate terminal adoption'
  case=Path(active['case']);r=read(case/'episode/result.json') if (case/'episode/result.json').exists() else {'task_id':active['task'],'status':'engineering_failure','official_score':None,'error':'retained worker exited without result'}
  results.append(r);done.add(active['task'])
  if r['status']=='completed' and isinstance(r.get('official_score'),(int,float)):
   if phase=='evolution':batch.append(read(case/'episode/trajectory.json'))
  else:
   proof=resolved.get(active['task'],{})
   repaired=(r.get('error')=="TypeError: scroll() missing 1 required positional argument: 'clicks'" and
             proof.get('error')==r['error'] and proof.get('result_sha256')==sha(case/'episode/result.json'))
   if not repaired:blocked=r.get('error') or r['status']
 split='train' if phase=='evolution' else 'heldout'
 pending=[t for t in tasks if t['split']==split and t['task_id'] not in done]
 return pending,batch,results,blocked

def coordinator(bench,resume=False):
 setup(bench);verify();from additive.evolution import Registry
 from additive.fragments import FragmentEvaluator
 root=R/'arms/without_memory';lock=(root/'batch.lock').open('a');fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
 assert resume and (R/'launch.json').exists(),'v2 only resumes the authorized retained experiment'
 assert not (R/'resume-v2-launch.json').exists(),'No duplicate v2 coordinator'
 prior=read(R/'progress.json');registry=Registry(root/'train/registry',config)
 assert registry.current()['version_id']==prior['version_id'],'Registry changed after paused progress'
 write(R/'resume-v2-launch.json',{'at':time.time(),'pid':os.getpid(),'protocol':'retained terminal adoption; no task replay','source_lock':sha(RELEASE/'source-lock.json'),'release':str(RELEASE)})
 evaluator=FragmentEvaluator(config,[],root/'fragment-evaluation-v2',base.Factory('without_memory'),base.NoGUI(),stop_requested=stop)
 tasks=read(R/'tasks.json');pending=[t for t in tasks if t['split']=='train'];test=[t for t in tasks if t['split']=='heldout'];active={};batch=[];results=[];updates=[];blocked=None;phase='evolution';frozen=None;queued=set()
 resolved=read(R/'RESOLVED-ENGINEERING-v2.json') if (R/'RESOLVED-ENGINEERING-v2.json').exists() else {}
 pending,batch,results,blocked=restore_progress(R,tasks,prior,resolved)
 updates=list(prior['updates']);phase=prior['phase']
 if phase=='test':frozen=read(R/'frozen-final-version.json')['version']
 def status(stage):
  write(R/'progress.json',{'at':time.time(),'pid':os.getpid(),'executor_release':str(RELEASE),'state':stage,'phase':phase,'benchmark':bench,'valid':sum(r['status']=='completed' for r in results),'successes':sum(r.get('official_score')==1 for r in results if r['status']=='completed'),'results':results,'remaining':len(pending),'active':[{'pid':p.pid,'task':t['task_id'],'case':str(case)} for p,t,case,key in active.values()],'waiting_dependency':[{'task':t['task_id'],'reason':dependency(t)} for t in pending if dependency(t)],'pending_learning':[t['task_id'] for t in batch],'updates':updates,'version_id':registry.current()['version_id'],'blocked':blocked,'frozen_version':frozen and frozen['version_id']})
 try:
  while not stop():
   for pid,(p,t,case,key) in list(active.items()):
    if p.poll() is None:break
    pool.release(bench,key);del active[pid]
    r=read(case/'episode/result.json') if (case/'episode/result.json').exists() else {'task_id':t['task_id'],'status':'engineering_failure','official_score':None,'error':'worker exited without result'}
    results.append(r)
    if r['status']=='completed' and isinstance(r.get('official_score'),(int,float)):
     if phase=='evolution':batch.append(read(case/'episode/trajectory.json'))
    else:blocked=r.get('error') or r['status']
   if blocked:
    status('draining_engineering_failure' if active else 'engineering_hold')
    if not active:break
    time.sleep(2);continue
   if phase=='evolution' and len(batch)==4 and not active:
    status('learning');updates.append(base.checkpoint('without_memory',root,config,registry,batch,evaluator,len(updates)+1));batch=[]
   if not pending and not active:
    if phase=='evolution':
     frozen=copy.deepcopy(registry.current());assert not frozen['task_experiences'];write(R/'frozen-final-version.json',{'at':time.time(),'version':frozen,'pending_tail_training':[t['task_id'] for t in batch],'policy':'No extra learning for incomplete batch; heldout never learns'});phase='test';pending=test.copy();batch=[]
    else:status('completed');write(R/'completion.json',{'at':time.time(),'results':results,'frozen_version_id':frozen['version_id']});break
   room=4-len(batch)-len(active) if phase=='evolution' else pool.CAPACITY[bench]-len(active)
   frontier=[t for t in pending if not dependency(t)][:max(0,room)]
   for t in frontier:
    if room<=0 or stop():break
    if dependency(t):continue
    key=SHARED.name+':'+ROOT.name+':'+bench+':'+phase+':'+t['task_id'];queued.add(key)
    if pool.request(bench,'without_memory',key) is None:continue
    case=R/'cases'/phase/t['task_id'];case.mkdir(parents=True,exist_ok=False)
    version=copy.deepcopy(frozen or registry.current());assert not version['task_experiences']
    if phase=='test':assert registry.current()['version_id']==frozen['version_id']
    write(case/'execution.json',{'at':time.time(),'executor_release':str(RELEASE),'source_lock':sha(RELEASE/'source-lock.json'),'benchmark':bench,'variant':'without_memory','task':t,'version':version,'config':config,'config_sha256':sha(R/'configs/without_memory.json')})
    env=dict(os.environ,ZH_BATCH_ROOT=str(R));log=(case/'worker.log').open('x')
    p=subprocess.Popen([str(PY),'-B','-u',__file__,'episode','--job',str(case/'execution.json')],env=env,stdout=log,stderr=subprocess.STDOUT,stdin=subprocess.DEVNULL,start_new_session=True,pass_fds=(pool.fd(bench,key),));log.close();pool.bind(bench,key,p.pid);queued.discard(key);active[p.pid]=(p,t,case,key);pending.remove(t);room-=1;time.sleep(2)
   status('running' if active else 'waiting_dependency' if pending and all(dependency(t) for t in pending) else 'waiting_capacity');time.sleep(2)
 except BaseException as e:
  blocked=type(e).__name__+': '+str(e);write(R/'failure.json',{'at':time.time(),'error':blocked,'traceback':traceback.format_exc()});status('engineering_hold')
  # Retain paid workers and keep their execution leases alive until they drain.
  while any(p.poll() is None for p,_,_,_ in active.values()):time.sleep(2)
 finally:
  for p,t,case,key in active.values():
   while p.poll() is None:time.sleep(2)
   pool.release(bench,key)
  for key in queued:pool.cancel(bench,key)
if __name__=='__main__':
 p=argparse.ArgumentParser();p.add_argument('mode',choices=['episode','run']);p.add_argument('--benchmark');p.add_argument('--job');p.add_argument('--resume',action='store_true');a=p.parse_args()
 if a.mode=='episode':episode(a.job)
 else:coordinator(a.benchmark,a.resume)
