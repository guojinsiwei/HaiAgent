"""Durable, single-attempt fixed baseline evaluation; isolated processes per task."""
import argparse, ast, contextlib, fcntl, hashlib, importlib.util, json, math, os
from pathlib import Path
import signal, subprocess, sys, time, traceback, uuid
ROOT=Path(os.environ.get('FIXED_BASELINE_ROOT',Path(__file__).resolve().parent)).resolve()
BASE=ROOT.parent
OLD=BASE/'gui-seed-selection-20261030'
PY=BASE/'methods-form-repair-20261030/.venv/bin/python'
OSPY=BASE/'suz-osworld20-20261023/.venv/bin/python'
def read(p):return json.loads(Path(p).read_text())
def write(p,v):
 p=Path(p);p.parent.mkdir(parents=True,exist_ok=True);q=p.with_name(p.name+'.'+str(os.getpid())+'.tmp');q.write_text(json.dumps(v,ensure_ascii=False,indent=2)+'\n');q.replace(p)
def stopped():return any((ROOT/n).exists() for n in ['USER-STOP.json','MAINTENANCE-HOLD.json'])
def designed_limit(reason):
 return any(s in str(reason).lower() for s in ['step_limit','wall-time limit','wall time limit','model request limit','effective_time_limit'])
def classify_stop(info,reason):
 reason=str(reason or '')
 if any(s in reason.lower() for s in ['budget','cannot reserve','reserve next request']):return 'budget_skip'
 expected_model_rejection=reason.startswith('unsupported GUI action after bounded repair:') and any(x in reason.lower() for x in ['missing fenced gui action','ambiguous multiple gui code blocks','non-gui call unavailable','non-gui import unavailable','coordinates outside full screenshot','no gui action','unsupported gui-only statement'])
 if expected_model_rejection:return None
 if info.get('engineering_stop') and not designed_limit(reason):return 'engineering_failure'
 if any(s in reason.lower() for s in ['transport','reserved','incomplete','protocol','executor_limit_or_protocol_stop']):return 'engineering_failure'
 return None
def verify_sources():
 for rel,h in read(ROOT/'source-lock.json')['files'].items():
  assert hashlib.sha256((ROOT/rel).read_bytes()).hexdigest()==h,rel
def item(bench,ident):return next(r for r in read(ROOT/'splits'/bench/'manifest.json')['tasks'] if r['id']==ident)
def task(bench,row):
 p=ROOT/'splits'/bench/row['path'];assert hashlib.sha256(p.read_bytes()).hexdigest()==row['sha256'];return read(p)
def model_config(bench,method,ident,out):
 cfg=read(BASE/'jz-live-validation-20261104/lite-osworld-solver-glm-20261107/transport.json')
 ledger=BASE/'jz-live-validation-20261104'/('osworld-six-glm-20261107' if bench=='osworld_verified' else 'webarena-lite-solver-glm-20261107')/'budget.sqlite'
 cfg.update(allow_live=True,task_id=ident,method=method,benchmark='osworld' if bench=='osworld_verified' else bench,
  mode='opencua_baseline',solver_model='glm-5.3-flash',role_model='glm-5.3-flash',reasoning_effort='low',
  max_steps=50 if bench=='osworld_verified' else 30,max_requests=150,max_seconds=7200,
  coordinate_type='absolute',platform='ubuntu',history_type='action_history',external_vlm_adapter=True,
  visual_overlay=False,visual_warnings=False,semantic_completion_audit=False,diagnostic_crops=False,
  disable_step_limit=False,bounded_response_recovery=False,transport_recoveries=0,recover_upstream_1210=False,
  clock_start_at_first_request=True,budget_cny=8,
  shared_budget={'path':str(ledger),'bucket':'fixed20261109/'+bench+'/'+method+'/'+out.name,'total_limit_cny':1000,'bucket_limit_cny':8})
 cfg.pop('provider_hold_file',None);cfg.pop('provider_key_file',None)
 return cfg
def make_agent(bench,method,ident,out):
 sys.path.insert(0,str(ROOT/'releases/v3/runtime'))
 from adapters.methods import MethodAgent
 cfg=model_config(bench,method,ident,out);write(out/'run-config.json',cfg)
 return MethodAgent(cfg,out)
def cold_slot(bench):
 @contextlib.contextmanager
 def slot():
  d=ROOT/'control'/('os-cold' if bench=='osworld_verified' else 'web-cold');d.mkdir(parents=True,exist_ok=True)
  held=None;start=time.monotonic()
  while held is None:
   if stopped():raise RuntimeError('user_stop')
   if time.monotonic()-start>14400:raise TimeoutError('cold admission timeout')
   memory=int(next(line.split()[1] for line in Path('/proc/meminfo').read_text().splitlines() if line.startswith('MemAvailable:')))
   full=next(line for line in Path('/proc/pressure/io').read_text().splitlines() if line.startswith('full '))
   io10=float(next(x.split('=')[1] for x in full.split() if x.startswith('avg10=')))
   if memory<24*1024*1024 or bench=='osworld_verified' and io10>=35:
    time.sleep(2);continue
   for i in range(4):
    f=(d/(str(i)+'.lock')).open('a')
    try:fcntl.flock(f,fcntl.LOCK_EX|fcntl.LOCK_NB);held=f;break
    except BlockingIOError:f.close()
   if held is None:time.sleep(1)
  try:yield
  finally:held.close()
 return slot()
def os_environment(raw,out):
 os.environ['FIXED_BASELINE_CASE_DIR']=str(out)
 sys.path.append(str(BASE/'suz-osworld20-20261023/.venv/lib/python3.12/site-packages'))
 sys.path.insert(0,str(ROOT/'os_environment'))
 from cache_assets import prefetch
 from grading_cache import prepare_cache
 from environment import make_environment
 source=OLD/'formal-assets/osworld'/raw['id'];dest=ROOT/'os_environment/assets'/raw['id']
 if source.exists() and not dest.exists():
  import shutil
  shutil.copytree(source,dest)
 prefetch(raw);cache=prepare_cache(ROOT/'os_environment/assets',out/'evaluation-cache',raw['id'])
 with cold_slot('osworld_verified'):
  env=make_environment(cache);write(out/'container.json',{'id':env.provider.container.id,'name':env.provider.container.name})
  try:obs=env.reset(task_config=raw)
  except BaseException:
   env.close();raise
 return env,obs
def grade(env):
 sys.path.insert(0,str(ROOT/'releases/v3/runtime'))
 from opencua_base.python.deadline_guard import evaluate
 return float(evaluate(env,600))
def run_os(row,method,out,preflight=False):
 raw=task('osworld_verified',row);env=None;agent=None
 result={'task_id':row['id'],'official_score':None,'error':None,'model_requests':0,'gui_actions':0}
 try:
  write(out/'status.json',{'phase':'initializing','at':time.time()})
  env,obs=os_environment(raw,out);(out/'initial.png').write_bytes(obs['screenshot'])
  if preflight:
   initial=grade(env);obs,_,_,_=env.step('pyautogui.moveTo(1,1)',pause=.2)
   (out/'after.png').write_bytes(obs['screenshot']);after=grade(env)
   assert math.isfinite(initial) and 0<=initial<=1 and initial==after
   write(out/'preflight.json',{'passed':True,'model_calls':0,'official_score_before':initial,'official_score_after':after,'task_sha256':row['sha256']});return
  agent=make_agent('osworld_verified',method,row['id'],out)
  while result['gui_actions']<50:
   if stopped():raise RuntimeError('user_stop')
   if time.monotonic()-agent.client.start>=7200:result['stop_reason']='effective_time_limit';break
   raw_output,actions,info=agent.predict(raw['instruction'],{'screenshot':obs['screenshot']})
   result['stop_reason']=agent.stopped
   failure=classify_stop(info,agent.stopped)
   if failure:
    result['status']=failure;raise RuntimeError(str(agent.stopped))
   if actions in (['DONE'],['FAIL']):
    if actions==['DONE'] or agent.stopped=='solver_declared_fail':env.step(actions[0],pause=0)
    break
   # Validate the complete proposal before executing any prefix.
   from opencua_base.python.actions import validate_actions
   validate_actions(actions)
   for action in actions:
    calls=len(ast.parse(action).body) if action!='WAIT' else 1
    if result['gui_actions']+calls>50:result['stop_reason']='gui_step_limit';break
    obs,_,done,_=env.step(action,pause=.5);result['gui_actions']+=calls
    if done:break
   else:done=False
   obs={'screenshot':env.controller.get_screenshot()};(out/'last-observation.png').write_bytes(obs['screenshot'])
   agent.record_feedback('unknown','Fresh screenshot returned; task success unverified')
   write(out/'status.json',{'phase':'solving','at':time.time(),'gui_actions':result['gui_actions'],'model_requests':len(agent.client.calls)})
   if done or result.get('stop_reason')=='gui_step_limit':break
  stop=result.get('stop_reason') or ''
  if any(s in stop for s in ['transport','reserved','incomplete','protocol','executor_limit_or_protocol_stop']):raise RuntimeError(stop)
  result['official_score']=grade(env)
 except BaseException as e:
  result['error']=type(e).__name__+': '+str(e)[:900];write(out/'failure.json',{'traceback':traceback.format_exc()})
  if preflight:write(out/'preflight.json',{'passed':False,'model_calls':0,'error':result['error']})
 finally:
  if agent:
   result.update(model_requests=len(agent.client.calls),actual_cost_cny=agent.client.spent,effective_seconds=time.monotonic()-agent.client.start)
   agent.close()
  if env:
   try:env.close()
   except BaseException as e:write(out/'cleanup-error.json',{'error':str(e)[:500]})
  if not preflight:
   result.setdefault('status','engineering_failure' if result['error'] else 'completed');write(out/'result.json',result)

def web_run(row,method,out,preflight=False):
 # The browser gets task GUI data and IPC only. Credentials stay in this process.
 import docker,types
 cfg=read(ROOT/'config.json');raw=task('webarena_verified',row)
 if not set(raw['sites'])<={'shopping','shopping_admin','reddit','gitlab'}:
  write(out/'result.json',{'status':'blocked_dependency','official_score':None,'error':'unsupported sites','model_requests':0});return
 sys.path[:0]=[str(ROOT),str(ROOT/'os_environment')]
 stub=types.ModuleType('formal_cloud_rpc');stub.R=ROOT
 stub.rpc=stub.upload=stub.download=stub.forwarding=lambda *a,**k:(_ for _ in ()).throw(RuntimeError('cloud prohibited'))
 sys.modules['formal_cloud_rpc']=stub
 from formal_college_web import LocalFixture
 import formal_web_host
 formal_web_host.startup_slot=lambda label:contextlib.nullcontext()
 fixture=LocalFixture(raw,out);browser=None;agent=None;cold=None;cold_held=False
 try:
  write(out/'status.json',{'phase':'private_site_initialization','at':time.time()})
  write(out/'cold-wait.json',{'waiting':True,'at':time.time(),'model_requests':0,'agent_gui_actions':0})
  cold=cold_slot('webarena_verified');cold.__enter__();cold_held=True
  urls=fixture.start()
  mapped=json.dumps(raw)
  for s,u in urls.items():mapped=mapped.replace('__'+s.upper()+'__',u)
  spec={'id':row['id'],'benchmark':'webarena_verified','method':method,'raw_task':raw,'task':json.loads(mapped),
   'task_bytes':json.dumps(raw,ensure_ascii=False,indent=2)+'\n','task_sha256':row['sha256'],'site_urls':urls,'private_routes':fixture.routes}
  spec['task']['site_urls']=urls
  write(out/'spec.json',spec)
  for name in ['method-ipc','environment-ipc']:(out/name).mkdir(exist_ok=True)
  name='fixed20261109-browser-'+uuid.uuid4().hex[:16]
  write(out/'browser-intent.json',{'name':name,'at':time.time(),'create_posts':1,'owner_pid':os.getpid()})
  from runtime_guard import create_named,start_known
  browser=create_named(fixture.client,cfg['browser_image'],name=name,
    command=['python','-u','/cloud/tools/college_browser_entry.py']+(['--preflight'] if preflight else []),entrypoint=None,
    runtime='runc',network=fixture.network.name,extra_hosts={'site':'127.0.0.1'},mem_limit='5g',nano_cpus=4_000_000_000,shm_size='1g',
    labels={'owner':'lizh639','experiment':ROOT.name,'purpose':'fixed-baseline-browser','task':row['id'],'method':method},
    environment={'CUDA_VISIBLE_DEVICES':'','NVIDIA_VISIBLE_DEVICES':'void','PLAYWRIGHT_BROWSERS_PATH':'/ms-playwright','PYTHONDONTWRITEBYTECODE':'1'},
    volumes={str(ROOT/'releases/v3/web-bundle/formal-web'):{'bind':'/cloud/formal-web','mode':'ro'},str(ROOT/'releases/v3/web-bundle/tools'):{'bind':'/cloud/tools','mode':'ro'},
     str(OLD/'upstream/VisualWebArena'):{'bind':'/cloud/upstream/visualwebarena','mode':'ro'},str(out):{'bind':'/cloud/runs/job','mode':'rw'}})
  write(out/'browser.json',{'id':browser.id,'name':browser.name});start_known(browser)
  started=time.monotonic()
  while True:
   if stopped():raise RuntimeError('user_stop')
   if cold_held and (out/'initial.png').exists():
    cold.__exit__(None,None,None);cold_held=False
    write(out/'cold-wait.json',{'waiting':False,'at':time.time(),'model_requests':0,'agent_gui_actions':0})
   for p in sorted((out/'method-ipc').glob('*.request.json')):
    target=p.with_name(p.name.replace('.request.','.response.'))
    if target.exists():continue
    req=read(p);op=req['op']
    try:
     if op=='probe':value={'passed':True,'model_calls':0}
     elif op=='init':
      assert agent is None;agent=make_agent('webarena_verified',method,row['id'],out)
      value={'max_steps':30,'system_prompt':agent.system_prompt}
     elif op=='set_prompt':assert req['value'].startswith(agent.system_prompt);agent.system_prompt=req['value'];value={}
     elif op=='predict':
      import base64
      text,actions,info=agent.predict(req['instruction'],{'screenshot':base64.b64decode(req['screenshot'])})
      value={'raw':text,'actions':actions,'info':info,'spent':agent.client.spent,'calls':len(agent.client.calls),'stopped':agent.stopped}
     elif op=='feedback':agent.record_feedback(req['status'],req['message']);value={}
     elif op=='close':value={}
     else:raise ValueError('Unknown IPC')
     write(target,{'ok':True,'value':value})
    except BaseException as e:write(target,{'ok':False,'error':type(e).__name__+': '+str(e)[:500]})
   browser.reload()
   if browser.status in ['exited','dead']:break
   if time.monotonic()-started>10800:raise TimeoutError('browser setup/execution bounded watchdog')
   time.sleep(.2)
  (out/'browser.log').write_bytes(browser.logs())
  if preflight:
   receipt=read(out/'native-check.json');assert receipt['passed'];write(out/'preflight.json',receipt)
  else:
   result=read(out/'result.json');result['status']=('budget_skip' if 'budget_limit:' in str(result.get('error')) else 'engineering_failure') if result.get('error') else 'completed'
   if agent:result.update(actual_cost_cny=agent.client.spent,model_requests=len(agent.client.calls))
   write(out/'result.json',result)
 except BaseException as e:
  write(out/('preflight.json' if preflight else 'result.json'),{'passed':False,'status':'engineering_failure','official_score':None,'error':type(e).__name__+': '+str(e)[:900],
   'model_requests':len(agent.client.calls) if agent else 0});write(out/'failure.json',{'traceback':traceback.format_exc()})
 finally:
  if agent:agent.close()
  if browser:
   try:
    browser.reload()
    if browser.status=='running':browser.stop(timeout=30)
    (out/'browser.log').write_bytes(browser.logs());browser.remove()
   except Exception as e:write(out/'cleanup-error.json',{'error':str(e)[:500]})
  fixture.close()
  if cold_held:cold.__exit__(None,None,None)
def main(a):
 verify_sources()
 if a.task:
  row=item(a.benchmark,a.task);out=ROOT/('preflight' if a.preflight else 'cases')/a.benchmark/a.method/row['id'];out.mkdir(parents=True,exist_ok=False)
  write(out/'binding.json',dict(row,release='v3',entry_sha256=hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),source_lock_sha256=hashlib.sha256((ROOT/'source-lock.json').read_bytes()).hexdigest()))
  (run_os if a.benchmark=='osworld_verified' else web_run)(row,a.method,out,a.preflight);return
 assert not (ROOT/'launch.json').exists(),'existing campaign; no competing launch'
 lock=(ROOT/'driver.lock').open('a');fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
 settings=read(ROOT/'control/settings.json')
 write(ROOT/'launch.json',{'at':time.time(),'pid':os.getpid(),'replicate':42,'release':'v3','settings':settings,'attempts_per_job':1})
 pending=[]
 for bench in ['osworld_verified','webarena_verified']:
  for row in read(ROOT/'splits'/bench/'manifest.json')['tasks']:
   if row['split']=='test':
    for method in ['vlaa_gui','agent_s3']:pending.append((bench,method,row['id']))
 active={};completed=[];blocked={};waiting_dependency=[]
 for job in list(pending):
  existing=ROOT/'cases'/job[0]/job[1]/job[2]
  if existing.exists():
   result=read(existing/'result.json') if (existing/'result.json').exists() else None
   assert result,'Existing incomplete attempt requires explicit audit; no replay'
   if result.get('status')!='completed':
    audit=read(ROOT/'authorized-terminal-handoff-v3.json')
    rel=str((existing/'result.json').relative_to(ROOT))
    assert audit['files'].get(rel)==hashlib.sha256((existing/'result.json').read_bytes()).hexdigest(),'Unapproved terminal handoff'
   else:assert result.get('error') is None and result.get('official_score') is not None
   completed.append({'benchmark':job[0],'method':job[1],'task':job[2],'status':result['status'],'score':result.get('official_score'),'retained':True});pending.remove(job);continue
  if job[0]=='webarena_verified' and not set(item(job[0],job[2])['sites'])<={'shopping','shopping_admin','reddit','gitlab'}:
   waiting_dependency.append({'benchmark':job[0],'method':job[1],'task':job[2],'sites':item(job[0],job[2])['sites']});pending.remove(job)
 while pending or active:
  settings=read(ROOT/'control/settings.json')
  if not stopped():
   for job in list(pending):
    bench,method,ident=job
    limit=settings['os_task_capacity'] if bench=='osworld_verified' else settings['web_task_capacity']
    if (bench,method) in blocked or sum(j[0]==bench for j in active)>=limit:continue
    if sum(j[:2]==job[:2] for j in active)>=settings['per_method_concurrency']:continue
    preflight=ROOT/'preflight'/bench/method
    if not any(read(p).get('passed') for p in preflight.glob('*/preflight.json')):continue
    assert not (ROOT/'cases'/bench/method/ident).exists(),'prior attempt retained'
    logs=ROOT/'logs-v3';logs.mkdir(exist_ok=True);log=(logs/(bench+'-'+method+'-'+ident+'.log')).open('x')
    p=subprocess.Popen([str(OSPY if bench=='osworld_verified' else PY),'-u',__file__,'--benchmark',bench,'--method',method,'--task',ident],stdout=log,stderr=subprocess.STDOUT,stdin=subprocess.DEVNULL,start_new_session=True)
    active[job]=(p,log);pending.remove(job)
    time.sleep(settings.get('episode_launch_interval_seconds',2))
  for job,(p,log) in list(active.items()):
   if p.poll() is None:continue
   log.close();path=ROOT/'cases'/job[0]/job[1]/job[2]/'result.json';v=read(path) if path.exists() else {'status':'engineering_failure','error':'worker exited without result'}
   if v['status']!='completed':blocked[job[:2]]=v.get('error',v['status'])
   completed.append({'benchmark':job[0],'method':job[1],'task':job[2],'status':v['status'],'score':v.get('official_score')});active.pop(job)
  write(ROOT/'progress.json',{'at':time.time(),'active':[{'benchmark':j[0],'method':j[1],'task':j[2],'pid':v[0].pid} for j,v in active.items()],
   'completed':completed,'pending':len(pending),'waiting_dependency':waiting_dependency,'settings':settings,'blocked':{'/'.join(k):v for k,v in blocked.items()}})
  if not active and (stopped() or all(j[:2] in blocked for j in pending)):break
  if not active and not any(any(read(p).get('passed') for p in (ROOT/'preflight'/j[0]/j[1]).glob('*/preflight.json')) and j[:2] not in blocked for j in pending):
   time.sleep(5);continue
  time.sleep(2)
 write(ROOT/'completion.json',read(ROOT/'progress.json'))
if __name__=='__main__':
 p=argparse.ArgumentParser();p.add_argument('--task');p.add_argument('--benchmark');p.add_argument('--method',default='agent_s3');p.add_argument('--preflight',action='store_true');main(p.parse_args())

