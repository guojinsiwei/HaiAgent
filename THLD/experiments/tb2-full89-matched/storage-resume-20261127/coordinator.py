from pathlib import Path
import fcntl,hashlib,json,os,subprocess,sys,time
from storage_guard import capacity,healthy,save,checkpoint
R=Path(__file__).resolve().parent
ORIGINAL=Path('/mnt/sdb/home/lizh639/thld-tb2-full89-matched-20261126')
PY='/mnt/sdb/home/lizh639/tb2-hld-v9-failed8-20261022/venv/bin/python'
def read(p,default=None):
    try:return json.loads(p.read_text())
    except (FileNotFoundError,json.JSONDecodeError):return default
def main():
    key=json.load(sys.stdin)['key']
    # Existing lock is reused without creating or truncating files on the old disk.
    with (ORIGINAL/'dispatch.lock').open('r') as original_lock,(R/'dispatch.lock').open('a') as local_lock:
        for lock in [original_lock,local_lock]:fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        verified=read(R/'VERIFIED.json');protocol=read(R/'ready.json');initial=read(R/'resume-plan.json')
        for name,digest in verified['deployment_sha256'].items():assert hashlib.sha256((R/name).read_bytes()).hexdigest()==digest,name
        assert healthy(capacity(R))
        with (R/'started.json').open('x') as f:json.dump(dict(time=time.time(),fresh_tasks=80,paid_retries=0),f)
        rows={x['task']:x for x in initial['preserved']}
        pending=[s for s in protocol['tasks'] if s['task'] in initial['pending']]
        assert len(rows)==9 and len(pending)==80
        for s in pending:rows[s['task']]=dict(task=s['task'],phase='queued',source=str(R))
        running={};specs={s['task']:s for s in protocol['tasks']}
        while pending or running:
            for task,proc in list(running.items()):
                state=read(R/'state'/f'{task}.json')
                if state:rows[task]=dict(state,source=str(R))
                if proc.poll() is not None:
                    if not state or state.get('phase')!='finished':rows[task].update(phase='finished',engineering_failure='Worker exited without terminal receipt; no replay')
                    del running[task]
            unfinished={s['base'] for s in pending}|{specs[t]['base'] for t in running}
            batch=next((b for b in protocol['batches'] if b['base'] in unfinished),None)
            available=capacity(R);admit=healthy(available)
            record=dict(time=time.time(),phase='running' if admit else 'waiting_storage',storage=available,batch=batch,active=list(running),pending=len(pending),rows=list(rows.values()))
            if not checkpoint(R/'progress.json',record):admit=False
            if admit and batch:
                while len(running)<batch['concurrency']:
                    spec=next((s for s in pending if s['base']==batch['base']),None)
                    if spec is None or not healthy(capacity(R)):break
                    task=spec['task']
                    assert not (R/'state'/f'{task}.started').exists()
                    assert not (R/'launches'/f'{task}.json').exists()
                    try:save(R/'launches'/f'{task}.json',dict(task=task,time=time.time(),phase='launch_intent'))
                    except OSError:break
                    pending.remove(spec)
                    env=dict(os.environ,THLD_BENCH_ROOT=spec['base'],TMPDIR=str(R/'tmp'),XDG_CACHE_HOME=str(R/'cache'),XDG_STATE_HOME=str(R/'host-state'))
                    with (R/'logs'/f'{task}.log').open('x') as log:
                        proc=subprocess.Popen([PY,str(R/'worker.py'),task],stdin=subprocess.PIPE,stdout=log,stderr=log,cwd=R,env=env)
                        proc.stdin.write(json.dumps(dict(key=key)).encode());proc.stdin.close()
                    running[task]=proc;rows[task].update(phase='dispatching')
                    checkpoint(R/'launches'/f'{task}.json',dict(task=task,pid=proc.pid,time=time.time(),phase='launched'))
            if pending or running:time.sleep(3 if admit else 15)
        records=list(rows.values());save(R/'results.json',records)
        save(R/'finished.json',dict(time=time.time(),total=89,passed=sum(str(x.get('reward')) in ('1','1.0') for x in records),records=records))
        checkpoint(R/'progress.json',dict(time=time.time(),phase='finished',active=[],pending=0,rows=records))
if __name__=='__main__':main()
