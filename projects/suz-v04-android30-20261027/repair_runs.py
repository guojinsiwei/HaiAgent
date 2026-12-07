"""Repair only the three zero-inference setup failures within original buckets."""
import fcntl,json,os,pathlib,subprocess,time
N=pathlib.Path(__file__).resolve().parent;T=N/'environments/expense-diagnostic';H=N/'environments/androidworld'
PY=N.parent/'opencua-baseline-516-20261026/osworld-repair2/.venv/bin/python'
lock=(N/'repair-runs.lock').open('a');fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
def read(p):
 try:return json.loads(p.read_text())
 except (OSError,ValueError):return {}
def save(p,data):
 tmp=p.with_suffix('.tmp');tmp.write_text(json.dumps(data,indent=2));tmp.replace(p)
env=dict(os.environ,CUDA_VISIBLE_DEVICES='',NVIDIA_VISIBLE_DEVICES='void',OPENBLAS_NUM_THREADS='1',OMP_NUM_THREADS='1')
rows=read(T/'task-manifest.json')['tasks'];jobs={};logs=N/'logs/repair';logs.mkdir(exist_ok=True)
for row in rows:
 old=H/'runs/androidworld/suz'/row['id'];assert not (old/'cost-ledger.jsonl').exists(),'Never redo paid solution'
 probe=T/'preflight/androidworld/suz'/row['id'];meta=dict(task=row['id'],path=row['path'],stage='preflight',old_attempt_preserved=str(old),original_paid_requests=0)
 if row['id']!='androidworld-ExpenseAddMultipleFromMarkor':
  log=(logs/(row['id']+'-preflight.log')).open('w')
  p=subprocess.Popen([str(PY),'-u',str(T/'launch.py'),'--task',row['path'],'--preflight'],cwd=T,env=env,stdout=log,stderr=log,start_new_session=True)
  meta.update(preflight_pid=p.pid);jobs[row['id']]=(meta,p,log)
 else:jobs[row['id']]=(meta,None,None)
deadline=time.monotonic()+1800
while jobs and time.monotonic()<deadline:
 for task,(meta,proc,handle) in list(jobs.items()):
  if meta['stage']=='preflight':
   probe=T/'preflight/androidworld/suz'/task;record=read(probe/'deployment.json')
   if record.get('status')=='engineering_failure':
    meta.update(stage='held_preflight_failed',error=record.get('error'));continue
   if record.get('status')!='preflight_passed':continue
   if (N/'accounting/provider-stop.json').exists():meta.update(stage='held_provider');continue
   out=T/'runs/androidworld/suz'/task
   if out.exists():raise RuntimeError('Existing repair attempt must not be replayed: '+str(out))
   if handle:handle.close()
   handle=(logs/(task+'-run.log')).open('w')
   proc=subprocess.Popen([str(PY),'-u',str(T/'launch.py'),'--task',meta['path']],cwd=T,env=env,stdout=handle,stderr=handle,start_new_session=True)
   meta.update(stage='running',pid=proc.pid,output=str(out),preflight=record['fingerprint'],same_original_budget=True)
   jobs[task]=(meta,proc,handle)
  elif meta['stage']=='running' and proc.poll() is not None:
   handle.close();out=pathlib.Path(meta['output']);result=read(out/'result.json');record=read(out/'deployment.json')
   meta.update(stage='finished',official_score=result.get('official_score'),error=result.get('error') or result.get('grading_error') or record.get('error'))
 data=dict(time=time.time(),model='glm-5.3-flash',source='isolated repaired initialization',old_runs_not_overwritten=True,
  total_budget_cny=240,task_budget_cny=8,automatic_replays=False,tasks=[m for m,_,_ in jobs.values()])
 save(N/'repair-runs-status.json',data)
 if all(m['stage'] in {'finished','held_preflight_failed','held_provider'} for m,_,_ in jobs.values()):break
 time.sleep(10)
