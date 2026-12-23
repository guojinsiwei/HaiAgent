"""Read only the single-arm replication. Never infer a score from a process exit."""
from pathlib import Path as P
import json,time,datetime,sys,os
from collections import Counter, defaultdict
root=P(__file__).resolve().parent/'five'
def get(p):
    try:return json.loads(p.read_bytes())
    except (FileNotFoundError,json.JSONDecodeError):return {}
def logs(p):
    if not p.exists():return []
    return [json.loads(b) for b in p.read_bytes().splitlines(True) if b.endswith(b'\n') and b.strip()]
def report():
    plan=get(root/'checked.json')
    status=get(root/'progress.json')
    rows=[]; interruptions=[]
    versions=defaultdict(Counter)
    for c in plan['jobs']:
        retry=get(root/'repairs'/(c['job']+'.json'))
        if retry:
            old=root/'runs'/c['job']
            prior=get(old/'outcome.json')
            assert prior['status']=='error' and not prior['official_present']
            assert retry['row']==c['row'] and retry['behavior']==c['behavior']
            events=logs(old/'parent/audit/provider-events.jsonl')
            interruptions.append(dict(task=c['row']['id'],original=c['job'],fresh=retry['job'],
                cause=prior['reason'],known_tokens=sum(x['tokens'] for x in events if x['event']=='settlement_accepted'),
                unresolved=sum(x['event']=='reconciliation_required' for x in events)))
            c=retry
        d=root/'runs'/c['job'];a=d/'parent/audit'
        z=get(d/'outcome.json');i=get(a/'pair-identity.json')
        ev=logs(a/'provider-events.jsonl')
        req={x['lease']:x for x in ev if x['event']=='request'}
        ids={x['lease']:x for x in ev if x['event']=='llm_identity'}
        ok={x['lease']:x for x in ev if x['event']=='settlement_accepted'}
        for x in ids.values():
            versions[c['label']][tuple(x.get(k) for k in ('returned_model','model_version','model_snapshot','system_fingerprint'))]+=1
        if i:assert i['task']==c['row']['id'] and i['source']==c['behavior'] and i['experiment']==c['experiment']
        if req:assert i and all(x['endpoint']=='https://api-cn.relaycore.cn/v1/responses' and x['requested_model']=='gpt-6.2-sol' for x in req.values())
        score=None
        if z.get('status')=='scored':
            assert z['score']==get(a/'official.json')['score'] and req and req.keys()==ids.keys()==ok.keys()
            score=z['score']
        fault=z.get('reason') or get(a/'provider-stop.json').get('reason') or status.get('errors',{}).get(c['job'])
        tools=0
        if c['label']=='delta_v4':
            tools=sum(x.get('type')=='tool_result' or x.get('type')=='tool_execution_end' for x in logs(a/'dsh.jsonl'))
        rows.append(dict(id=c['row']['id'],arm=c['label'],job=c['job'],benchmark=c['row']['benchmark'],source=i.get('source'),
            state=z.get('status','running' if d.exists() else 'waiting'),requests=len(req),settled=len(ok),identified=len(ids),
            tokens=sum(x['tokens'] for x in ok.values()),roles=dict(Counter(x['role'] for x in req.values())),
            age=round(time.time()-ev[-1]['time']) if ev else None,score=score,tools=tools,reason=fault))
    brief={}
    for arm in ['delta_v4']:
        z=[x for x in rows if x['arm']==arm]
        brief[arm]=dict(state=dict(Counter(x['state'] for x in z)),passed=sum(x['score']==1 for x in z),
            responding=sum(x['settled']>0 for x in z),executing=sum(x['tools']>0 for x in z),requests=sum(x['requests'] for x in z),
            settled=sum(x['settled'] for x in z),known_tokens=sum(x['tokens'] for x in z),roles=dict(sum([Counter(x['roles']) for x in z],Counter())),
            versions=[dict(returned=m,version=v,snapshot=s,fingerprint=f,count=n) for (m,v,s,f),n in versions[arm].items()])
    return dict(time=datetime.datetime.now().astimezone().isoformat(timespec='seconds'),groups=plan['groups'],
        active=sum(x['state']=='running' for x in rows),unready=status.get('preparing'),
        waiting=sum(x['state']=='waiting' for x in rows),interruptions=interruptions,
        task_count=len(set(x['id'] for x in rows)),overlap=len(set(x['id'] for x in rows)&set(plan['excluded'])),held=status.get('held'),
        age=round(time.time()-status.get('time',time.time())),brief=brief,faults=[x['job'] for x in rows if x['reason']],rows=rows)
if __name__=='__main__':
    data=report()
    if '--brief' in sys.argv:data.pop('rows')
    print(json.dumps(data,ensure_ascii=False))
