"""Finite deployment completion: requeue confirmed faults only after matching checks pass."""
import fcntl,json,os,signal,subprocess,sys,time
from pathlib import Path
R=Path(__file__).resolve().parent;sys.path.insert(0,str(R))
from release_gate import verify
from dispatch import process_identity,recover_active
from run_job import output
def read(p):
 try:return json.loads(p.read_text())
 except (OSError,ValueError):return {}
def save(p,v):
 t=p.with_suffix('.finishsetup.tmp');t.write_text(json.dumps(v,indent=2));t.replace(p)
lock=(R/'finish-setup.lock').open('a');fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
deadline=time.monotonic()+1800;history=R/'deployment-history'/('finish-setup-'+str(time.time_ns()));history.mkdir();retried=[]
while time.monotonic()<deadline:
 release=verify();jobs=read(R/'jobs.json');q=read(R/'queue-state.json');eligible=[]
 for i in q.get('failed',[]):
  j=jobs[i];b=j['benchmark'];p=output(j);d={}
  for n in ['deployment.json','worker-status.json','result.json']:d.update(read(p/n))
  error=str(d.get('error',''));gate=read(R/'gates'/(b+'.json'))
  if not gate.get('passed') or gate.get('release_sha256')!=release['release_sha256']:continue
  specific=False
  if 'database is locked' in error:specific=True
  elif b=='osworld' and 'Declared GUI application window not ready before inference' in error:
   specific='"preflight": true, "passed": true' in (R/'setup-repair-preflight-osworld.log').read_text()
  elif b=='androidworld' and j['task']=='androidworld-SimpleSmsReplyMostRecent' and 'IndexError: list index out of range' in error:
   specific='"preflight": true, "passed": true' in (R/'setup-repair-preflight-androidworld.log').read_text()
  if specific:eligible.append(i)
 if eligible:
  s=read(R/'status.json');pid=s['pid'];identity=process_identity(pid);assert identity and str(R/'dispatch.py') in identity['command'];os.kill(pid,signal.SIGSTOP)
  try:
   s=read(R/'status.json');q=read(R/'queue-state.json');recover_active(q,jobs,release)
   batch=history/str(time.time_ns());batch.mkdir();save(batch/'status-before.json',s);save(batch/'state-before.json',q)
   for i in eligible:
    assert i in q['failed'] and i in q['done'] and not any(a['job']==i and process_identity(a['pid']) for a in s['active'])
    j=jobs[i];p=output(j);target=R/'preserved-engineering-attempts'/batch.parent.name/batch.name/j['benchmark']/j['task'];target.parent.mkdir(parents=True,exist_ok=True);p.rename(target)
    for k in ['started','done','failed']:q[k]=[x for x in q[k] if x!=i]
    retried.append(dict(job=i,task=j['task'],preserved=str(target),time=time.time(),budget_unchanged=True))
   save(R/'queue-state.json',q);save(R/'adoption.json',dict(active=s['active']))
   os.kill(pid,signal.SIGTERM);os.kill(pid,signal.SIGCONT)
   for _ in range(50):
    if not process_identity(pid):break
    time.sleep(.1)
   assert not process_identity(pid)
   python=R.parent/'opencua-baseline-516-20261026/osworld-repair2/.venv/bin/python'
   with (R/'queue.log').open('a') as f:child=subprocess.Popen([str(python),'-u',str(R/'dispatch.py')],cwd=R,stdout=f,stderr=f,start_new_session=True)
  except BaseException:
   if process_identity(pid):os.kill(pid,signal.SIGCONT)
   raise
 probes=read(R/'setup-repair-start.json').get('probes',[])
 alive=[p for p in probes if process_identity(p['pid'])]
 gates={b:read(R/'gates'/(b+'.json')).get('passed') for b in ['osworld','androidworld','webarena_verified']}
 record=dict(time=time.time(),stage='waiting_for_zero_model_checks' if alive else 'finished' if all(gates.values()) else 'needs_attention',gates=gates,retried=retried,probe_pids=[p['pid'] for p in alive],history=str(history),model_calls=0)
 save(R/'setup-repair-finish-status.json',record)
 if not alive:print(json.dumps(record));break
 time.sleep(10)
else:save(R/'setup-repair-finish-status.json',dict(time=time.time(),stage='check_deadline_reached',retried=retried,history=str(history),model_calls=0))
