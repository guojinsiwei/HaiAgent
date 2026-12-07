from pathlib import Path
import json,time,collections
R=Path(__file__).resolve().parent
def read(p,default=None):
    try:return json.loads(p.read_text())
    except (FileNotFoundError,json.JSONDecodeError):return default
protocol=read(R/'ready.json');progress=read(R/'progress.json',{})
rows={s['task']:dict(task=s['task'],phase='queued') for s in protocol['tasks']}
for row in progress.get('rows',[]):rows[row['task']]=row
for task in rows:
    state=read(R/'state'/f'{task}.json')
    if state:rows[task]=state
requests={};actual=[];configs=[]
for p in (R/'jobs').glob('*/*/agent/thld/requests.jsonl'):
    task=p.parents[3].name.removeprefix('thld-');local={}
    for line in p.read_text().splitlines():
        try:row=json.loads(line);local[row['id']]=row
        except (json.JSONDecodeError,KeyError):pass
    requests.update(local)
    if any(row.get('status')=='settled' for row in local.values()):actual.append(task)
    config=read(p.parent/'effective-config.json')
    if config:configs.append(dict(task=task,config=config))
launch=read(R/'launch-5.json') or read(R/'launch.json',{});living=False
entry=R/('coordinator_5.py' if (R/'launch-5.json').exists() else 'coordinator.py')
try:
    p=Path('/proc')/str(launch['pid'])
    living=(p/'stat').read_text().split()[21]==launch['start_ticks'] and str(entry).encode() in (p/'cmdline').read_bytes().split(b'\0')
except (FileNotFoundError,KeyError):pass
summary=dict(time=time.time(),host=protocol['deployment_host'],coordinator_alive=living,total=89,counts=dict(collections.Counter(x['phase'] for x in rows.values())),active=progress.get('active',[]),pending=progress.get('pending'),tasks_with_model_responses=actual,requests=len(requests),settled_requests=sum(r.get('status')=='settled' for r in requests.values()),unknown_requests=sum(r.get('status')=='unknown' for r in requests.values()),settled_tokens=sum(r.get('tokens',0) for r in requests.values()),estimated_settled_cny=sum(r.get('costMicroCny',0) for r in requests.values())/1e6,configs=configs,engineering_failures=[r for r in rows.values() if r.get('engineering_failure')])
summary['concurrency']=progress.get('concurrency',progress.get('batch',{}).get('concurrency'))
print(json.dumps(summary,indent=2))
