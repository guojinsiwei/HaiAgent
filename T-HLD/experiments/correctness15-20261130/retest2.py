from pathlib import Path
import base64,json,subprocess
code=r'''
from pathlib import Path
import fcntl,hashlib,json,os,shutil,subprocess,sys,tarfile,time
P=Path('/mnt/data3/surf3/t-hld-correctness15-20261130')
R=Path('/mnt/data3/surf3/t-hld-retest2-no-request-cap-20261130')
R.mkdir()
tasks=['largest-eigenval','code-from-image']
ready=json.loads((P/'ready.json').read_text());assert ready['max_requests'] is None
with tarfile.open(P/'runtime.tar.gz') as t:assert b'maxRequests' not in t.extractfile('thld-entry.mjs').read()
for n in ['worker.py','agents.py','entry_harbor.py','environment_start.py','storage_guard.py','migrated_proxy.py','runtime.tar.gz']:
 shutil.copy2(P/n,R/n)
for n in ['venv','tools']:(R/n).symlink_to((P/n).resolve(),target_is_directory=True)
for n in ['state','logs']:(R/n).mkdir()
ready.update(tasks=[s for s in ready['tasks'] if s['task'] in tasks],total_tasks=2,fresh_tasks=2,concurrency=2,campaign_microcny=16000000,
 scope='User-authorized fresh retests; parent results retained',parent=str(P),max_requests=None,
 retest_reasons={'largest-eigenval':'400-request cutoff','code-from-image':'User-requested repeat; previous submission at360, reward0'})
worker=r"""
from pathlib import Path
import fcntl,hashlib,json,os,subprocess,sys,time
from storage_guard import capacity,healthy,save
R=Path(__file__).resolve().parent
lock=(R/'dispatch.lock').open('a');fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
ready=json.loads((R/'ready.json').read_text());P=Path(ready['parent'])
for n,h in ready['deployment_sha256'].items():assert hashlib.sha256((R/n).read_bytes()).hexdigest()==h
key=json.load(sys.stdin)['key'];pending=list(ready['tasks']);running={}
assert not list((R/'state').glob('*.started'))
while pending or running:
 for task,p in list(running.items()):
  if p.poll() is not None:del running[task]
 parent=json.loads((P/'progress.json').read_text())
 disk={str(p):capacity(p) for p in [R,Path('/mnt/data4/docker/lib')]}
 # Parent dispatch has priority while its pending queue is nonempty, preventing
 # races with its five-worker refill. Once empty, parent occupancy only declines.
 if not parent['pending'] and not (P/'USER-STOP').exists() and not (R/'USER-STOP').exists() and all(healthy(d) for d in disk.values()):
  while pending and len(parent['active'])+len(running)<5 and len(running)<2:
   spec=pending.pop(0);task=spec['task'];env=dict(os.environ,THLD_BENCH_ROOT=spec['base'],PATH=str(R/'tools')+':'+os.environ['PATH'])
   with (R/'logs'/f'{task}.log').open('x') as log:
    p=subprocess.Popen([str(R/'venv/bin/python'),str(R/'worker.py'),task],cwd=R,env=env,stdin=subprocess.PIPE,stdout=log,stderr=log)
    p.stdin.write(json.dumps({'key':key}).encode());p.stdin.close()
   running[task]=p
 save(R/'progress.json',dict(time=time.time(),active=list(running),pending=[s['task'] for s in pending],parent_active=parent['active'],parent_pending=len(parent['pending']),global_limit=5))
 if pending or running:time.sleep(3)
save(R/'finished.json',dict(time=time.time(),records=[json.loads(p.read_text()) for p in (R/'state').glob('*.json')]))
"""
(R/'coordinator.py').write_text(worker)
ready['deployment_sha256']={n:hashlib.sha256((R/n).read_bytes()).hexdigest() for n in ['runtime.tar.gz','worker.py','agents.py','entry_harbor.py','environment_start.py','storage_guard.py','coordinator.py']}
(R/'ready.json').write_text(json.dumps(ready,indent=2))
payload=sys.stdin.buffer.read();assert json.loads(payload)['key']
with (R/'campaign.log').open('x') as log:
 child=subprocess.Popen([str(R/'venv/bin/python'),str(R/'coordinator.py')],cwd=R,stdin=subprocess.PIPE,stdout=log,stderr=log,start_new_session=True)
 child.stdin.write(payload);child.stdin.close()
receipt=dict(pid=child.pid,start_ticks=(Path('/proc')/str(child.pid)/'stat').read_text().split()[21],time=time.time(),tasks=tasks,request_limit=None,global_concurrency=5,waiting_for_capacity=True)
(R/'launch.json').write_text(json.dumps(receipt,indent=2));print(json.dumps(receipt))
'''
cmd='python3 -c "import base64;exec(base64.b64decode(\''+base64.b64encode(code.encode()).decode()+'\'))"'
payload={'key':Path('.runtime-secrets/taotoken-evolution-20261123.key').read_text().strip()}
r=subprocess.run(['ssh','-T','-o','BatchMode=yes','surf3-new',cmd],input=json.dumps(payload),text=True,capture_output=True,timeout=120)
print(r.stdout);print(r.stderr);raise SystemExit(r.returncode)
