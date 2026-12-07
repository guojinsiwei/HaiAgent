from pathlib import Path
import json,sys,time,subprocess,os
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
    if record.get('phase')!='finished':record.update(task=task,phase='engineering_failure',worker_exit=result.returncode)
    return record
def main():
    key=json.load(sys.stdin)['key'];protocol=read(R/'ready.json');specs=protocol['tasks']
    (R/'started.json').open('x').write(json.dumps(dict(time=time.time(),task_count=89,concurrency=2,paid_retries=0)))
    rows={s['task']:dict(task=s['task'],phase='queued',source='new_attempt') for s in specs}
    for task in protocol['reuse_tasks']:rows[task].update(phase='existing_batch',source=str(PREV))
    # Preserve the existing two slots until its six-task coordinator has drained.
    while True:
        for row in read(PREV/'results.json',[]):
            rows[row['task']]=dict(row,phase='finished',source=str(PREV))
        save('progress.json',dict(time=time.time(),phase='waiting_existing_batch',rows=list(rows.values())))
        if (PREV/'finished.json').exists():
            launch=read(PREV/'launch.json',{});p=Path('/proc')/str(launch.get('pid',0))/'cmdline'
            if not p.exists() or str(PREV/'campaign.py').encode() not in p.read_bytes():break
        time.sleep(15)
    assert len(read(PREV/'results.json',[]))==6
    for task in protocol['reuse_tasks']:
        assert rows[task]['phase']=='finished'
    pending=[s for s in specs if s['task'] not in protocol['reuse_tasks']]
    with ThreadPoolExecutor(max_workers=2) as pool:
        futures={pool.submit(execute,s,key):s['task'] for s in pending}
        for future in as_completed(futures):
            task=futures[future]
            try:rows[task]=future.result()
            except Exception as e:rows[task]=dict(task=task,phase='engineering_failure',error=str(e).replace(key,'[redacted]'))
            save('progress.json',dict(time=time.time(),phase='running',rows=list(rows.values())))
    records=list(rows.values());save('results.json',records)
    save('finished.json',dict(time=time.time(),total=89,passed=sum(str(x.get('reward')) in ('1','1.0') for x in records),records=records))
if __name__=='__main__':main()
