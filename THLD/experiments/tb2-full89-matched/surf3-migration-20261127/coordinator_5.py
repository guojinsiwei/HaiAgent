"""Resume the same 89 tasks at user-requested concurrency 5; adopt live work."""
from pathlib import Path
import fcntl,hashlib,json,os,socket,subprocess,sys,time
from storage_guard import capacity,healthy,checkpoint,save
R=Path(__file__).resolve().parent
PY=str(R/'venv/bin/python')
def read(p,default=None):
    try:return json.loads(p.read_text())
    except (FileNotFoundError,json.JSONDecodeError):return default
def main():
    assert socket.gethostname()=='l20-G8600-V7'
    lock=(R/'dispatch.lock').open('a');fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
    key=json.load(sys.stdin)['key'];protocol=read(R/'ready.json')
    proof=read(R/'MIGRATION-VERIFIED.json')
    for name,digest in proof['deployment_sha256'].items():
        assert hashlib.sha256((R/name).read_bytes()).hexdigest()==digest,name
    specs=protocol['tasks'];assert len(specs)==len({s['task'] for s in specs})==89
    from resume_support import workers,restore
    override=read(R/'CONCURRENCY-5.json')
    assert override['concurrency']==5
    for name,digest in override['deployment_sha256'].items():
        assert hashlib.sha256((R/name).read_bytes()).hexdigest()==digest,name
    live=workers(R)
    rows,pending,running=restore(R,specs,live);can_write=True
    save(R/'RESUME-5-ADOPTED.json',dict(time=time.time(),adopted=live,pending=len(pending),concurrency=5))
    docker_root=proof['docker_root']
    while pending or running:
        for task,proc in list(running.items()):
            state=read(R/'state'/f'{task}.json')
            if state:rows[task]=state
            if proc.poll() is not None:
                state=read(R/'state'/f'{task}.json')
                if state:rows[task]=state
                if not state or state.get('phase')!='finished':rows[task].update(phase='finished',engineering_failure='Worker exited without terminal receipt; no replay')
                del running[task]
        unfinished={s['base'] for s in pending}|{s['base'] for s in specs if s['task'] in running}
        batch=next((b for b in protocol['batches'] if b['base'] in unfinished),None)
        disk=dict(output=capacity(R),docker=capacity(docker_root))
        admitted=can_write and all(healthy(v) for v in disk.values()) and not (R/'USER-STOP').exists()
        if batch and admitted:
            while len(running)<5:
                spec=next((s for s in pending if s['base']==batch['base']),None)
                if spec is None:break
                task=spec['task'];pending.remove(spec)
                assert not (R/'state'/f'{task}.started').exists()
                env=dict(os.environ,THLD_BENCH_ROOT=spec['base'],PATH=str(R/'tools')+':'+os.environ['PATH'])
                with (R/'logs'/f'{task}.log').open('x') as log:
                    proc=subprocess.Popen([PY,str(R/'worker.py'),task],stdin=subprocess.PIPE,stdout=log,stderr=log,cwd=R,env=env)
                    proc.stdin.write(json.dumps(dict(key=key)).encode());proc.stdin.close()
                running[task]=proc;rows[task].update(phase='dispatching')
        can_write=checkpoint(R/'progress.json',dict(time=time.time(),phase='running' if admitted else 'dispatch_paused',batch=batch,concurrency=5,active=list(running),pending=len(pending),disk=disk,rows=list(rows.values())))
        if pending or running:time.sleep(3)
    records=list(rows.values());save(R/'results.json',records)
    save(R/'finished.json',dict(time=time.time(),total=89,passed=sum(str(x.get('reward')) in ('1','1.0') for x in records),engineering_failures=sum(bool(x.get('engineering_failure')) for x in records),records=records))
if __name__=='__main__':main()
