"""Read-only on surf3. Report live receipts and use only complete matched pairs for estimates."""
from pathlib import Path
from datetime import datetime,timezone,timedelta
from collections import Counter
import json
def read(p):
    try:return json.loads(p.read_bytes())
    except (FileNotFoundError,json.JSONDecodeError):return {}
def events(p):
    if p.is_file():
        with p.open('rb') as fp:
            for line in fp:
                if line.endswith(b'\n'):yield json.loads(line)
root=Path('/mnt/data3/surf3/tb2-delta2-v8p-expanded-20261214')
ctrl=root.parent/'delta2-harness-v8p-20261214'
plan=read(root/'timing-plan.json')
proto=read(root/'protocol.json')
health=read(root/'health.json')
rows=read(root/'admissions.json').get('rows') or read(root/'claimed-pending.json')['rows']
repair=read(ctrl/'repair-state.json')
meta=read(ctrl/'repair.json')
replacement=root.with_name(root.name+'-sse1')
repair_rows=read(replacement/'admissions.json').get('rows',[])
replaced=None
if meta and repair_rows:
    assert meta['extra']==str(replacement)
    assert read(root/'paired-study.json')==read(replacement/'paired-study.json')
    new,=[r for r in repair_rows if r['state']!='historical']
    prev,=[r for r in rows if r['job']==meta['original']]
    assert prev['state']=='engineering_failure' and prev['attempt_id']==meta['oldAttempt']
    assert new['job']==meta['replacement'] and new['job']!=prev['job']
    assert (new['task'],new['arm'])==(prev['task'],prev['arm'])
    assert new.get('attempt_id')!=prev['attempt_id']
    replaced=dict(original=prev['job'],excludedTokens=sum(
        e['tokens'] for f in (root/'jobs'/prev['job']).glob('*/agent/live/provider-events.jsonl')
        for e in events(f) if e['event']=='settlement_accepted'))
    rows=[new if r['job']==prev['job'] else r for r in rows]
ident=Counter()
data=[]
for r in rows:
    d={k:r.get(k) for k in ('task','arm','state','preflight_ok','engineering_clean')}
    result=r.get('result') or {}
    d.update(score=result.get('reward'),reason=result.get('reason'))
    data.append(d)
    origin=replacement if r['job']==meta.get('replacement') else root
    paths=list((origin/'jobs'/r['job']).glob('*/agent/live'))
    if len(paths)!=1:continue
    live=paths[0]
    rec=list(events(live/'provider-events.jsonl'))
    req=[e for e in rec if e['event']=='request']
    settlements=[e for e in rec if e['event']=='settlement_accepted']
    identities=[e for e in rec if e['event']=='llm_identity']
    for e in identities:
        ident[(d['arm'],e.get('returned_model'),e.get('model_version'),e.get('model_snapshot'),e.get('system_fingerprint'))]+=1
    pin=read(live/'monitor-ablation.json')
    bound=(pin.get('trialArm')==r['arm'] and pin.get('task')==r['task'] and pin.get('monitorEnabled') is False and
           pin.get('policy')==plan['policies'][r['arm']] and pin.get('validation')==plan['validation'] and
           pin.get('plannerProtocol')==3 and pin.get('plannerEnabled') and pin.get('criticEnabled') and
           all(e['requested_model']==proto['model'] and e['endpoint']==proto['endpoint'] for e in req))
    def ids(items):return set(i['lease'] for i in items)
    complete=(len(req)==len(identities)==len(settlements)==len(ids(req))>0 and ids(req)==ids(identities)==ids(settlements))
    d.update(physical=len(req),settled=len(settlements),identity_count=len(identities),policy_ok=bound,
             roles=Counter(e['role'] for e in req),tokens=sum(e['tokens'] for e in settlements),
             stop=read(live/'provider-stop.json').get('reason'),last=rec[-1].get('time') if rec else None)
    d['valid']=bool(d['state']=='done' and d['engineering_clean'] and complete and bound and not d['stop'] and d['score'] in (0,1))
    changes=set()
    loaded=[]
    d['waits']=d['switched']=d['adopted']=0
    try:
        for file in (live/'kz').glob('*.jsonl'):
            for e in events(file):
                if e['event']=='delta_review_policy_loaded':
                    loaded.append(e.get('sourceHash')==plan['sourceHash'] and e.get('validationId')==plan['validation']
                                  and e.get('policyId')==pin.get('policyId') and e.get('taskId')==d['task'])
                if e['event']=='completion_wait_for_progress':d['waits']+=1
                if e['event']=='harness_decision' and e['action']!=e['baseline']:changes.add(e['decisionId'])
                if e['event'] in ('semantic_route_selected','semantic_route_switched') and e.get('source')=='planner':
                    trigger=e.get('trigger') or {}
                    if isinstance(trigger,dict) and (trigger.get('evolution') or {}).get('decisionId') in changes:
                        d['adopted']+=1
                        d['switched']+=int(e['event']=='semantic_route_switched')
        d['changed']=len(changes)
    except PermissionError:d['journal']='pending'
    d['source_ok']=all(loaded) if loaded else None
    d['valid']=bool(d['valid'] and d['source_ok'])
both=[]
for t in plan['tasks']:
    pair=[row for row in data if row['task']==t and row.get('valid')]
    if len(pair)==2 and len({r['arm'] for r in pair})==2:both.extend(pair)
joint={r['task'] for r in both}-{r['task'] for r in both if not r['score']}
groups={}
for arm in plan['policies']:
    records=[r for r in data if r['arm']==arm]
    val=[r for r in records if r.get('valid')]
    pairs=[r for r in both if r['arm']==arm]
    groups[arm]=dict(counts=Counter(r['state'] for r in records),clean=len(val),passes=sum(r['score'] for r in val),
        pairedCount=len(pairs),pairedPass=sum(r['score'] for r in pairs),pairedTokens=sum(r['tokens'] for r in pairs),
        jointPass=len(joint),jointTokens=sum(r['tokens'] for r in pairs if r['task'] in joint),
        **{k:sum(r.get(k,0) for r in records) for k in ('physical','settled','identity_count','waits','changed','adopted','switched')})
print(json.dumps(dict(asOf=datetime.now(timezone(timedelta(hours=8))).isoformat(),state=health.get('state'),
    launched=(root/'launch-once.marker').is_file(),source=plan['sourceHash'],registration=plan['validation'],
    ingress=read(root/'ingress-verified.json'),endpoint=proto['endpoint'],requested_model=proto['model'],
    versions=[dict(arm=k[0],returned=k[1],version=k[2],snapshot=k[3],fingerprint=k[4],count=n) for k,n in ident.items()],
    repair=repair,replaced=replaced,groups=groups,rows=data)))
