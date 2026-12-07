"""Adopt live original workers, then repair zero-call failures in the same slots."""
from pathlib import Path
import fcntl,hashlib,json,os,subprocess,sys,time
R=Path(__file__).resolve().parent
ORIGINAL=R.parent
PY='/mnt/sdb/home/lizh639/tb2-hld-v9-failed8-20261022/venv/bin/python'
def read(p,default=None):
    try:return json.loads(p.read_text())
    except (FileNotFoundError,json.JSONDecodeError):return default
def save(name,value):
    p=R/name;temp=p.with_suffix('.tmp');temp.write_text(json.dumps(value,indent=2));temp.replace(p)
def workers(root):
    found={}
    for p in Path('/proc').iterdir():
        if not p.name.isdigit():continue
        try:
            args=(p/'cmdline').read_bytes().split(b'\0');entry=str(root/'worker.py').encode()
            if entry in args:
                task=args[args.index(entry)+1].decode()
                found[task]=dict(pid=int(p.name),start_ticks=(p/'stat').read_text().split()[21])
        except (FileNotFoundError,PermissionError,IndexError):pass
    return found
def alive(identity):
    try:return (Path('/proc')/str(identity['pid'])/'stat').read_text().split()[21]==identity['start_ticks']
    except FileNotFoundError:return False

def main():
    key=json.load(sys.stdin)['key']
    lock=(ORIGINAL/'dispatch.lock').open('a');fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
    verified=read(R/'VERIFIED.json');protocol=read(R/'ready.json');repair=verified['repair_tasks']
    for name,digest in verified['deployment_sha256'].items():assert hashlib.sha256((R/name).read_bytes()).hexdigest()==digest,name
    adopted=workers(ORIGINAL);assert not workers(R)
    assert all(task not in adopted for task in repair)
    (R/'started.json').open('x').write(json.dumps(dict(time=time.time(),adopted=adopted,repair_tasks=repair,paid_retries=0)))
    rows={};running={};pending=[];processes={}
    for spec in protocol['tasks']:
        task=spec['task'];old=read(ORIGINAL/'state'/f'{task}.json')
        if task in repair:
            assert old and old.get('engineering_failure') and not (ORIGINAL/'jobs'/('thld-'+task)).exists()
            rows[task]=dict(task=task,phase='queued',prior=old,source=str(R));pending.append(spec)
        elif task in adopted:
            rows[task]=dict(old or {},source=str(ORIGINAL));running[task]=dict(identity=adopted[task],root=ORIGINAL)
        elif old:
            rows[task]=dict(old,source=str(ORIGINAL))
            if old['phase']!='finished':rows[task].update(phase='finished',engineering_failure='Original worker exited without terminal receipt; no replay')
        elif (ORIGINAL/'state'/f'{task}.started').exists():
            rows[task]=dict(task=task,phase='finished',engineering_failure='Original launch marker without terminal receipt; no replay',source=str(ORIGINAL))
        else:rows[task]=dict(task=task,phase='queued',source=str(R));pending.append(spec)
    # Explicit recovery candidates go first within their original historical batch.
    pending.sort(key=lambda s:(next(i for i,b in enumerate(protocol['batches']) if b['base']==s['base']),s['task'] not in repair))
    specs={s['task']:s for s in protocol['tasks']}
    while pending or running:
        for task,job in list(running.items()):
            state=read(job['root']/'state'/f'{task}.json')
            if state:rows[task]=dict(state,source=str(job['root']))
            proc=processes.get(task)
            living=proc.poll() is None if proc else alive(job['identity'])
            if not living:
                if not state or state.get('phase')!='finished':rows[task].update(phase='finished',engineering_failure='Worker exited without terminal receipt; no replay')
                del running[task]
        unfinished={s['base'] for s in pending}|{specs[t]['base'] for t in running}
        batch=next((b for b in protocol['batches'] if b['base'] in unfinished),None)
        if batch:
            while len(running)<batch['concurrency']:
                spec=next((s for s in pending if s['base']==batch['base']),None)
                if spec is None:break
                task=spec['task'];pending.remove(spec)
                assert not (R/'state'/f'{task}.started').exists()
                with (R/'logs'/f'{task}.log').open('x') as log:
                    proc=subprocess.Popen([PY,str(R/'worker.py'),task],stdin=subprocess.PIPE,stdout=log,stderr=log,cwd=R,env=dict(os.environ,THLD_BENCH_ROOT=spec['base']))
                    proc.stdin.write(json.dumps(dict(key=key)).encode());proc.stdin.close()
                processes[task]=proc;running[task]=dict(root=R);rows[task].update(phase='dispatching')
        save('progress.json',dict(time=time.time(),phase='running',batch=batch,active=list(running),pending=len(pending),rows=list(rows.values())))
        if pending or running:time.sleep(3)
    records=list(rows.values());save('results.json',records)
    save('finished.json',dict(time=time.time(),total=89,passed=sum(str(x.get('reward')) in ('1','1.0') for x in records),engineering_failures=sum(bool(x.get('engineering_failure')) for x in records),records=records))
if __name__=='__main__':main()
