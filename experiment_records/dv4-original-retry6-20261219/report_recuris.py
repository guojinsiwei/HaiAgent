"""Read Delta_v4 vs the frozen Recuris comparator plus one authorized clean retry."""
from pathlib import Path as P
import json,time,datetime,sys,os
from collections import Counter, defaultdict
here=P(__file__).resolve().parent
root=here/'live'
original=here.parent/'dv5-pair25-20261219/live'
retry=here.parent/'recuris-traps-retry-20261219/live'
def get(p):
    try:return json.loads(p.read_bytes())
    except (FileNotFoundError,json.JSONDecodeError):return {}
def logs(p):
    if not p.exists():return []
    return [json.loads(b) for b in p.read_bytes().splitlines(True) if b.endswith(b'\n') and b.strip()]
def report():
    plan=get(root/'checked.json')
    status=get(root/'progress.json')
    rows=[]
    versions=defaultdict(Counter)
    original_plan=get(original/'checked.json')
    controls={j['row']['id']:(original,j) for j in original_plan['jobs'] if j['label']=='recuris'}
    assert len(controls)==25 and all(c['label']=='delta_v4' and controls[c['row']['id']][1]['row']==c['row'] for c in plan['jobs'])
    retry_plan=get(retry/'checked.json')
    if retry_plan:
        assert len(retry_plan['jobs'])==1
        rep=retry_plan['jobs'][0]
        rid='longcli:61810_traps'
        before=controls[rid][1]
        assert rep['label']=='recuris' and rep['row']==before['row'] and rep['behavior']==before['behavior']
        assert rep['job']!=before['job'] and not get(original/'runs'/before['job']/'parent/audit/official.json')
        controls[rid]=(retry,rep)
    prev=here.parent/'dv4-original-25-20261219/live'
    v4={j['job']:(prev,j) for j in get(prev/'checked.json')['jobs']}
    assert len(v4)==25 and len(plan['jobs'])==len(plan['replaces'])==6
    for j in plan['jobs']:
        k=plan['replaces'][j['job']]
        src,old=v4[k]
        assert src==prev and j['row']==old['row'] and j['behavior']==old['behavior']
        assert not (src/'runs'/k/'parent/audit/official.json').exists()
        v4[k]=(root,j)
    for source,c in [*v4.values(),*controls.values()]:
        d=source/'runs'/c['job'];a=d/'parent/audit'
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
        fault=z.get('reason') or get(a/'provider-stop.json').get('reason') or get(source/'progress.json').get('errors',{}).get(c['job'])
        rr=get(a/'recuris/state.json')
        tools=rr.get('usage',{}).get('nativeTools',0)+rr.get('usage',{}).get('metadataTools',0)
        if c['label']=='delta_v4':
            tools=sum(x.get('type')=='tool_result' or x.get('type')=='tool_execution_end' for x in logs(a/'dsh.jsonl'))
        rows.append(dict(id=c['row']['id'],batch=source.parent.name,arm=c['label'],job=c['job'],benchmark=c['row']['benchmark'],source=i.get('source'),
            state=z.get('status','running' if d.exists() else 'waiting'),requests=len(req),settled=len(ok),identified=len(ids),
            tokens=sum(x['tokens'] for x in ok.values()),roles=dict(Counter(x['role'] for x in req.values())),
            age=round(time.time()-ev[-1]['time']) if ev else None,score=score,tools=tools,reason=fault))
    brief={}
    for arm in ['delta_v4','recuris']:
        z=[x for x in rows if x['arm']==arm]
        brief[arm]=dict(state=dict(Counter(x['state'] for x in z)),passed=sum(x['score']==1 for x in z),
            responding=sum(x['settled']>0 for x in z),executing=sum(x['tools']>0 for x in z),requests=sum(x['requests'] for x in z),
            settled=sum(x['settled'] for x in z),known_tokens=sum(x['tokens'] for x in z),roles=dict(sum([Counter(x['roles']) for x in z],Counter())),
            versions=[dict(returned=m,version=v,snapshot=s,fingerprint=f,count=n) for (m,v,s,f),n in versions[arm].items()])
    paired={a:{z['id']:z for z in rows if z['arm']==a and z['score'] is not None} for a in brief}
    both=set.intersection(*(set(v) for v in paired.values()))
    solved={j for j in both if all(v[j]['score']==1 for v in paired.values())}
    paired_summary=dict(n=len(both),common_pass=len(solved),arms={
        a:dict(passed=sum(v[j]['score'] for j in both),tokens=sum(v[j]['tokens'] for j in both),
               common_pass_tokens=sum(v[j]['tokens'] for j in solved)) for a,v in paired.items()})
    return dict(paired=paired_summary,time=datetime.datetime.now().astimezone().isoformat(timespec='seconds'),groups=plan['groups'],
        active=len(status.get('active',[])),comparator_retry=bool(retry_plan),unready=status.get('preparing'),waiting=len(status.get('waiting',[])),
        task_count=len(set(x['id'] for x in rows)),overlap=len(set(x['id'] for x in rows)&set(plan['excluded'])),held=status.get('held'),
        age=round(time.time()-status.get('time',time.time())),brief=brief,faults=[x['job'] for x in rows if x['reason']],rows=rows)
if __name__=='__main__':
    data=report()
    if '--brief' in sys.argv:data.pop('rows')
    print(json.dumps(data,ensure_ascii=False))
