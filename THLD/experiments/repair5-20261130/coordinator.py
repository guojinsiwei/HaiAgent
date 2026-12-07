from pathlib import Path
import fcntl,hashlib,json,os,subprocess,sys,time
from storage_guard import capacity,healthy,save
R=Path(__file__).resolve().parent
lock=(R/'dispatch.lock').open('a');fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
ready=json.loads((R/'ready.json').read_text())
assert {s['task'] for s in ready['tasks']}=={'code-from-image','tune-mjcf','portfolio-optimization','count-dataset-tokens','largest-eigenval'}
for n,d in ready['deployment_sha256'].items():assert hashlib.sha256((R/n).read_bytes()).hexdigest()==d,n
key=json.load(sys.stdin)['key']
pending=list(ready['tasks']);running={}
assert not list((R/'state').glob('*.started')),'Never replay an admitted attempt'
while pending or running:
    for task,p in list(running.items()):
        if p.poll() is not None:
            state=R/'state'/f'{task}.json'
            if not state.exists() or json.loads(state.read_text()).get('phase')!='finished':
                save(state,dict(task=task,phase='finished',engineering_failure='Worker exited without terminal state; no retry'))
            del running[task]
    disk={str(p):capacity(p) for p in [R,Path('/mnt/data4/docker/lib')]}
    if not (R/'USER-STOP').exists() and all(healthy(v) for v in disk.values()):
        while pending and len(running)<2:
            s=pending.pop(0);task=s['task']
            env=dict(os.environ,THLD_BENCH_ROOT=s['base'],PATH=str(R/'tools')+':'+os.environ['PATH'])
            with (R/'logs'/f'{task}.log').open('x') as log:
                p=subprocess.Popen([str(R/'venv/bin/python'),str(R/'worker.py'),task],cwd=R,env=env,stdin=subprocess.PIPE,stdout=log,stderr=log)
                p.stdin.write(json.dumps({'key':key}).encode());p.stdin.close()
            running[task]=p
    save(R/'progress.json',dict(time=time.time(),active=list(running),pending=[s['task'] for s in pending],disk=disk))
    if pending or running:time.sleep(3)
save(R/'finished.json',dict(time=time.time(),records=[json.loads(p.read_text()) for p in (R/'state').glob('*.json')]))
