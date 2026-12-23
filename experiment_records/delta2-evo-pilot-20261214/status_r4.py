"""Read-only status of the R4 stability subset. Run from the R4 root."""
import json, collections, time
from pathlib import Path
def read(p):
    return json.loads(p.read_bytes()) if p.is_file() else {}
def events(p):
    if not p or not p.is_file():return []
    return [json.loads(row) for row in p.read_bytes().splitlines(keepends=True) if row.endswith(b'\n')]
def leases(rows,event):
    return collections.Counter(x['lease'] for x in rows if x['event']==event)
now=time.time()
state=read(Path('dispatch.json'))
pid=Path('/proc')/str(state.get('pid',0))
print(time.strftime('%F %T %Z'),state.get('state'),'live', (pid/'cwd').resolve()==Path.cwd() and b'stability_r4.py' in (pid/'cmdline').read_bytes(),'HOLD',Path('HOLD').exists(),'waiting',state.get('waiting'),'old_active',state.get('old_active'))
s=Path('study')
models=collections.Counter()
total=collections.Counter()
for p in sorted(s.glob('attempts/*/*/job.json')):
    j=read(p)
    a=p.parent/'audit'
    if not a.exists():a=s/'results'/j['id']
    e=events(next((a/'kz').glob('*.jsonl'),None))
    q=events(a/'provider-events.jsonl')
    l=events(a/'host-ledger.jsonl')
    req=leases(q,'request')
    paid=leases(q,'settlement_accepted')
    observed=leases(q,'llm_identity')
    host=leases(l,'settled')
    opened=[int(now-i['time']) for i in q if i['event']=='request' and not paid[i['lease']]]
    headers=collections.Counter(x['status'] for x in l if x['event']=='headers')
    kinds=collections.Counter(i['event'] for i in e)
    for x in q:
        if x['event']=='llm_identity':
            models[tuple(x.get(k) for k in ['returned_model','model_version','model_snapshot','system_fingerprint'])]+=1
    errors=collections.Counter(x['kind'] for x in l if x['event']=='error')
    pins=[(i['sourceHash'][:10],i['criticEnabled'],i['monitorEnabled']) for i in e if i['event']=='delta_review_policy_loaded']
    stats=dict(requests=sum(req.values()),settled=sum(paid.values()),tokens=sum(x['tokens'] for x in q if x['event']=='settlement_accepted'),
               tools=kinds['outcome'],plans=kinds['semantic_plan_accepted'],api_errors=sum(errors.values()),
               missing_versions=sum((paid-observed).values()),ledger_diff=sum((paid-host).values())+sum((host-paid).values()),
               repeated_leases=sum(n>1 for n in req.values()),retries=sum(x['event']=='request' and bool(x.get('retryOf')) for x in q),
               native_errors=sum(x.get('nativeError')==True for x in e if x['event']=='outcome'))
    total.update(stats)
    print(j['task'],'score',read(a/'official.json').get('score'),'claim',(p.parent.parent/'in-flight').exists(),'open_seconds',opened,'stop',read(a/'provider-stop.json').get('reason'),'HTTP',dict(headers),dict(errors),pins)
    print({k:v for k,v in stats.items() if v},'roles',dict(collections.Counter(x.get('role') for x in q if x['event']=='request')),'review',{k:v for k,v in kinds.items() if 'critic' in k or 'deferred' in k or 'edit_advice' in k})
    print('route',list(set((x['endpoint'],x['peer'],x['requested_model']) for x in q if x['event']=='request')))
print('total',dict(total),'observed',dict(models))
