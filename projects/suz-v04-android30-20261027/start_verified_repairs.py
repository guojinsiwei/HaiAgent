"""Finish original zero-call tasks only after each repaired preflight passes."""
import fcntl,json,os,pathlib,sqlite3,subprocess,time
N=pathlib.Path(__file__).resolve().parent;H=N/'environments/androidworld';T=N/'environments/initialization-r2'
PY=N.parent/'opencua-baseline-516-20261026/osworld-repair2/.venv/bin/python'
lock=(N/'verified-repairs.lock').open('a');fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
def read(p):
 try:return json.loads(p.read_text())
 except (OSError,ValueError):return {}
def save(p,x):
 tmp=p.with_suffix('.tmp');tmp.write_text(json.dumps(x,indent=2));tmp.replace(p)
original={r['id']:r for r in read(H/'task-manifest.json')['tasks']};rows=read(T/'task-manifest.json')['tasks'];assert len(rows)==4
meta={r['id']:dict(task=r['id'],stage='waiting_for_own_preflight') for r in rows};active={};logs=N/'logs/verified-repair';logs.mkdir(exist_ok=True)
assert not (N/'verified-repair-launch.json').exists(),'Refuse duplicate recovery scheduling'
save(N/'verified-repair-launch.json',dict(time=time.time(),scope='four originally selected zero-call tasks',tasks=list(meta),total_limit_cny=240,bucket_limit_cny=8))
deadline=time.monotonic()+10800
while time.monotonic()<deadline:
 for row in rows:
  task=row['id'];entry=meta[task]
  if entry['stage']=='waiting_for_own_preflight':
   assert task in original and row['sha256']==original[task]['sha256']
   gate=read(T/'preflight/androidworld/suz'/task/'deployment.json')
   if gate.get('status')=='engineering_failure':entry.update(stage='held_failed_preflight',error=gate.get('error'));continue
   if gate.get('status')!='preflight_passed':continue
   if (N/'accounting/provider-stop.json').exists():entry.update(stage='held_provider');continue
   assert not (H/'runs/androidworld/suz'/task/'cost-ledger.jsonl').exists()
   with sqlite3.connect('file:'+str(N/'accounting/budget.sqlite')+'?mode=ro',uri=True,timeout=10) as db:
    assert db.execute('select count(*) from calls where bucket=?',('androidworld/suz/'+task,)).fetchone()[0]==0
   assert not (T/'runs/androidworld/suz'/task).exists()
   entry.update(stage='launching',preflight=gate['fingerprint']);save(N/'verified-repairs-status.json',dict(time=time.time(),tasks=list(meta.values())))
   log=(logs/(task+'.log')).open('w')
   proc=subprocess.Popen([str(PY),'-u',str(T/'launch.py'),'--task',row['path']],cwd=T,
    env=dict(os.environ,CUDA_VISIBLE_DEVICES='',NVIDIA_VISIBLE_DEVICES='void',OPENBLAS_NUM_THREADS='1',OMP_NUM_THREADS='1'),stdout=log,stderr=log,start_new_session=True)
   active[task]=(proc,log);entry.update(stage='running',pid=proc.pid,output=str(T/'runs/androidworld/suz'/task))
  elif entry['stage']=='running':
   proc,log=active[task]
   if proc.poll() is None:continue
   log.close();out=pathlib.Path(entry['output']);result=read(out/'result.json');deployment=read(out/'deployment.json')
   entry.update(stage='finished',official_score=result.get('official_score'),error=result.get('error') or result.get('grading_error') or deployment.get('error'))
 save(N/'verified-repairs-status.json',dict(time=time.time(),same_original_tasks=True,total_limit_cny=240,bucket_limit_cny=8,tasks=list(meta.values())))
 if all(r['stage'] in {'finished','held_failed_preflight','held_provider'} for r in meta.values()):break
 time.sleep(10)
