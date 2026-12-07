from pathlib import Path
import fcntl,hashlib,json,os,subprocess,sys,time
from storage_guard import capacity,healthy,save
R=Path(__file__).resolve().parent
lock=(R/'dispatch.lock').open('a');fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
ready=json.loads((R/'ready.json').read_text());P=Path(ready['parent'])
for n,h in ready['deployment_sha256'].items():assert hashlib.sha256((R/n).read_bytes()).hexdigest()==h,n
key=json.load(sys.stdin)['key'];pending=list(ready['tasks']);running={}
assert len(pending)==15 and not list((R/'state').glob('*.started'))
while pending or running:
 for task,p in list(running.items()):
  if p.poll() is not None:
   f=R/'state'/f'{task}.json'
   if not f.exists() or json.loads(f.read_text()).get('phase')!='finished':
    save(f,dict(task=task,phase='finished',engineering_failure='Worker exited without terminal receipt; no retry'))
   del running[task]
 parent=json.loads((P/'progress.json').read_text())
 disk={str(p):capacity(p) for p in [R,Path('/mnt/data4/docker/lib')]}
 # The parent retains refill priority. Once its pending queue is empty it can
 # only release slots, so this separate dispatcher cannot race its refill.
 if not parent['pending'] and not (P/'USER-STOP').exists() and not (R/'USER-STOP').exists() and all(healthy(d) for d in disk.values()):
  while pending and len(parent['active'])+len(running)<5:
   spec=pending.pop(0);task=spec['task'];env=dict(os.environ,THLD_BENCH_ROOT=spec['base'],PATH=str(R/'tools')+':'+os.environ['PATH'])
   with (R/'logs'/f'{task}.log').open('x') as log:
    p=subprocess.Popen([str(R/'venv/bin/python'),str(R/'worker.py'),task],cwd=R,env=env,stdin=subprocess.PIPE,stdout=log,stderr=log)
    p.stdin.write(json.dumps({'key':key}).encode());p.stdin.close()
   running[task]=p
 save(R/'progress.json',dict(time=time.time(),active=list(running),pending=[s['task'] for s in pending],parent_active=parent['active'],parent_pending=len(parent['pending']),global_limit=5,disk=disk))
 if pending or running:time.sleep(3)
save(R/'finished.json',dict(time=time.time(),records=[json.loads(p.read_text()) for p in (R/'state').glob('*.json')]))
