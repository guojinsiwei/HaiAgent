"""Read-only checks. Never combine incomplete accounting with complete paired usage."""
import json,time,os,datetime
from pathlib import Path as P
from collections import Counter
from stage import O,matched,H,B,N,V,read,sha
def get(p):return read(p) if p.is_file() else {}
def events(p):
    if p.is_file():
        for line in p.read_bytes().splitlines(True):
            if line.endswith(b'\n') and line.strip():yield json.loads(line)
def meters(r,a):
    log=list(events(a/'provider-events.jsonl'))
    req={e['lease']:e for e in log if e['event']=='request'}
    ids={e['lease']:e for e in log if e['event']=='llm_identity'}
    ok={e['lease']:e for e in log if e['event']=='settlement_accepted'}
    r.update(requests=len(req),settled=len(ok),known_tokens=sum(v['tokens'] for v in ok.values()),
             roles=dict(Counter(v['role'] for v in req.values())),stop=get(a/'provider-stop.json').get('reason'),
             last_event=log[-1]['event'] if log else None,age_s=round(time.time()-log[-1]['time']) if log else None)
    if r['label']=='v3':assert not {'monitor','supervisor','advisor','diagnostic_advisor'}.intersection(r['roles'])
    assert all(e.get('requested_model')==r['model'] and e.get('endpoint')=='https://api-cn.relaycore.cn/v1/responses' for e in req.values())
    versions=Counter(tuple(v.get(k) for k in ['returned_model','model_version','model_snapshot','system_fingerprint']) for v in ids.values())
    r['versions']=[dict(returned=k[0],version=k[1],snapshot=k[2],fingerprint=k[3],count=n) for k,n in versions.items()]
    if r.get('score') in (0,1):assert req and req.keys()==ids.keys()==ok.keys() and not r['stop']
    if a.exists() and r['label']=='v3':
        try:
            checks=[e for p in (a/'kz').glob('*.jsonl') for e in events(p) if e.get('event')=='delta_review_policy_loaded']
            r['review_verified']=bool(checks) and all(e.get('sourceHash')==V and e.get('policy')==dict(version=2,stallThreshold=3) for e in checks)
        except PermissionError:r['review_verified']=None
def status():
    d=H/'five';p=get(d/'progress.json');saved=read(d/'retained.json')
    scores={(x['task'],x['label']):x for x in saved}
    rows=[]
    for c,b,prev in zip(read(d/'checked.json')['jobs'],read(d/'delta.json'),read(O/'checked.json')['jobs']):
        prior=O/'runs'/prev['job'];prior_z=get(prior/'outcome.json')
        fresh=(d/'runs'/c['job']).exists()
        if fresh:assert not prior.exists() or prior_z.get('status')=='error'
        elif prior.exists():c=prev
        assert c['row']==b['row'] and c['label']==b['label']
        run=d/'runs'/c['job'] if fresh else prior;a=run/'parent/audit';z=get(run/'outcome.json')
        pin=get(a/'pair-identity.json')
        if pin:assert pin['source']==b['source'] and pin['experiment']==c['experiment'] and pin['roleConfig']['monitorEnabled']==(b['source']==N)
        r=dict(benchmark=c['row']['benchmark'],task=c['row']['task'],job=c['job'],source=pin.get('source'),
            label=c['label'],model='gpt-6.2-sol',score=z.get('score') if z.get('status')=='scored' else None,
            state=z.get('status','running' if run.exists() else 'pending'),reason=z.get('reason'))
        r.update(fresh=fresh,previous_failure=prior_z.get('reason'),transport_ready=sum(1 for e in events(a/'transport81.jsonl') if e.get('phase')=='transport_ready'))
        if r['state']=='error' and not fresh and c['job'] in read(O/'progress.json')['done'] and r['reason'] in ('gpt_invalid_sse_json','gpt_stream_missing_final_receipt'):
            r['state']='awaiting_restart'
        meters(r,a)
        if r['state']=='scored':
            assert z['environment']==b['environment'] and z['score']==read(a/'official.json')['score']
            t=read(a/'pair-transport.json')
            assert t['ok'] and not t['unsettled'] and t['tokens']==r['known_tokens']
            k=c['row']['id'],c['label']
            assert k not in scores
            scores[k]=dict(task=k[0],label=k[1],score=r['score'],tokens=t['tokens'],audit=str(a),versions=t['versions'])
        rows.append(r)
    paired=sorted(t for t,l in scores if l=='delta' and (t,'v3') in scores)
    common=[t for t in paired if all(scores[t,l]['score']==1 for l in ('v3','delta'))]
    summary={l:dict(passed=sum(scores[t,l]['score'] for t in paired),tokens=sum(scores[t,l]['tokens'] for t in paired),common_tokens=sum(scores[t,l]['tokens'] for t in common)) for l in ('delta','v3')}
    return dict(time=datetime.datetime.now(datetime.timezone.utc).isoformat(),progress=p,original=get(O/"progress.json"),states=dict(Counter(x['state'] for x in rows)),
         paired=len(paired),common=len(common),summary=summary,rows=rows,scored=list(scores.values()))
print(json.dumps(status()))
