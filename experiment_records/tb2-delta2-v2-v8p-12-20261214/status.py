"""Read-only on surf3. No requests. Match the historical task IDs."""
from pathlib import Path
from datetime import datetime,timezone,timedelta
from collections import Counter
import json

base=Path('/mnt/data3/surf3')
new=base/'tb2-delta2-v2-v8p-12-20261214'
old=base/'tb2-delta2-monitor12-20261213'
def read(p):
    try:return json.loads(p.read_bytes())
    except (FileNotFoundError,json.JSONDecodeError):return {}
def events(p):
    if p.is_file():
        with p.open('rb') as f:
            for line in f:
                if line.endswith(b'\n'):yield json.loads(line)
models=Counter()
def report(folder,arm):
    plan=read(folder/'timing-plan.json')
    result={}
    for row in read(folder/'admissions.json')['rows']:
        if row['arm']!=arm:continue
        task=row['task']
        terminal=row.get('result') or {}
        item=result[task]=dict(task=task,state=row['state'],preflight=row.get('preflight_ok'),
            score=terminal.get('reward'),reason=terminal.get('reason'),valid=False)
        paths=list((folder/'jobs'/row['job']).glob('*/agent/live'))
        if len(paths)!=1:continue
        live=paths[0]
        provider=list(events(live/'provider-events.jsonl'))
        req,settled,ids=([e for e in provider if e['event']==kind] for kind in ['request','settlement_accepted','llm_identity'])
        for e in ids:
            models[(arm,e.get('returned_model'),e.get('model_version'),e.get('model_snapshot'),e.get('system_fingerprint'))]+=1
        pin=read(live/'monitor-ablation.json')
        bound=(pin.get('arm')=='monitor-off' and pin.get('arm' if folder==old else 'trialArm')==arm
          and pin.get('policy')==plan['policies'][arm] and pin.get('task')==task
          and pin.get('validation')==plan['validation'] and pin.get('monitorEnabled') is False and pin.get('plannerEnabled')
          and pin.get('criticEnabled') and (folder==old or pin.get('plannerProtocol')==3))
        source=[]
        different=0
        try:
            for f in (live/'kz').glob('*.jsonl'):
                for e in events(f):
                    if e.get('event')=='delta_review_policy_loaded':
                        source.append(e['sourceHash']==plan['sourceHash'] and e['policy']==pin['policy'] and
                            e['taskId']==task and e['validationId']==plan['validation'] and
                            (folder==old or e.get('profile')=='delta2-v2-v8p'))
                    if e.get('event')=='harness_decision' and e['action']!=e['baseline']:different+=1
        except PermissionError:source=[]
        same=lambda records:{r['lease'] for r in records}
        complete=(len(req)==len(settled)==len(ids)==len(same(req))>0 and same(req)==same(settled)==same(ids))
        route=all(r['requested_model']=='gpt-6.2-sol' and r['endpoint']=='https://api-cn.relaycore.cn/v1/responses' and r['role']!='monitor' for r in req)
        item.update(requests=len(req),settled=len(settled),tokens=sum(r['tokens'] for r in settled),identity=len(ids),
            roles=Counter(r['role'] for r in req),source=all(source) if source else None,
            binding=bound,route=route,changed=different,stop=read(live/'provider-stop.json').get('kind'))
        item['valid']=bool(item['state']=='done' and row.get('engineering_clean') and item['score'] in [0,1] and
                            bound and route and complete and item['source'] and not item['stop'] and not different)
    return result

past=report(old,'monitor-off')
live=report(new,'incumbent')
assert set(live)==set(past) and len(live)==12
matched=[k for k in past if past[k]['valid'] and live[k]['valid']]
joint=[k for k in matched if past[k]['score']==live[k]['score']==1]
def compare(tasks):
    return dict(count=len(tasks),passes=[sum(r[k]['score'] for k in tasks) for r in [past,live]],
                tokens=[sum(r[k]['tokens'] for k in tasks) for r in [past,live]])
health=read(new/'health.json')
print(json.dumps(dict(time=datetime.now(timezone(timedelta(hours=8))).isoformat(),state=health['state'],
    authPaused=health.get('auth_paused'),ingress=read(new/'ingress-verified.json'),model=read(new/'protocol.json')['model'],
    counts=Counter(r['state'] for r in live.values()),paired=compare(matched),joint=compare(joint),
    versions=[dict(arm=a,returned=m,version=v,snapshot=s,fingerprint=f,count=n) for (a,m,v,s,f),n in models.items()],
    historical=list(past.values()),current=list(live.values()))))
