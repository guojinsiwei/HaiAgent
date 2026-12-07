from pathlib import Path
import hashlib,json,sys,time,subprocess,os,fcntl
from concurrent.futures import ThreadPoolExecutor,as_completed
R=Path(__file__).resolve().parent
PY='/mnt/sdb/home/lizh639/tb2-hld-v9-failed8-20261022/venv/bin/python'
PREV=Path('/mnt/sdb/home/lizh639/thld-tb2-regression6b-20261126')

def save(name,value):
    p=R/name;tmp=p.with_suffix('.tmp');tmp.write_text(json.dumps(value,indent=2));tmp.replace(p)
def read(p,default=None):
    try:return json.loads(p.read_text())
    except (FileNotFoundError,json.JSONDecodeError):return default
def execute(spec,key):
    task=spec['task'];env=dict(os.environ,THLD_BENCH_ROOT=spec['base'])
    with (R/'logs'/f'{task}.log').open('x') as log:
        result=subprocess.run([PY,str(R/'worker.py'),task],input=json.dumps(dict(key=key)),text=True,cwd=R,env=env,stdout=log,stderr=log)
    record=read(R/'state'/f'{task}.json',{})
    if record.get('phase')!='finished':record.update(task=task,phase='finished',engineering_failure=f'worker exit {result.returncode}')
    return record
def main():
    lock=(R/'dispatch.lock').open('a');fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
    key=json.load(sys.stdin)['key'];protocol=read(R/'ready.json');specs=protocol['tasks']
    for name,digest in protocol['deployment_sha256'].items():
        assert hashlib.sha256((R/name).read_bytes()).hexdigest()==digest, name
    assert len(specs)==len({s['task'] for s in specs})==89
    (R/'started.json').open('x').write(json.dumps(dict(time=time.time(),task_count=89,concurrency_by_batch=[2,4],paid_retries=0)))
    rows={s['task']:dict(task=s['task'],phase='queued') for s in specs}
    # Drain the prior, differently configured experiment without importing its scores.
    while not (PREV/'finished.json').exists():
        save('progress.json',dict(time=time.time(),phase='waiting_previous_batch',rows=list(rows.values())))
        time.sleep(15)
    for batch in protocol['batches']:
        pending=[s for s in specs if s['base']==batch['base']]
        save('progress.json',dict(time=time.time(),phase='running',batch=batch,rows=list(rows.values())))
        with ThreadPoolExecutor(max_workers=batch['concurrency']) as pool:
            futures={pool.submit(execute,s,key):s['task'] for s in pending}
            for future in as_completed(futures):
                task=futures[future]
                try:rows[task]=future.result()
                except Exception as e:rows[task]=dict(task=task,phase='finished',engineering_failure=str(e).replace(key,'[redacted]'))
                save('progress.json',dict(time=time.time(),phase='running',batch=batch,rows=list(rows.values())))
    records=list(rows.values());save('results.json',records)
    save('finished.json',dict(time=time.time(),total=89,passed=sum(str(x.get('reward')) in ('1','1.0') for x in records),engineering_failures=sum(bool(x.get('engineering_failure')) for x in records),records=records))
if __name__=='__main__':main()
