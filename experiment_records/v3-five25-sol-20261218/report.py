"""Read-only checks. Never combine incomplete accounting with complete paired usage."""
import json,time,os,datetime
from pathlib import Path as P
from collections import Counter
from stage import H,B,N,V,read,sha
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
    assert not {'monitor','supervisor','advisor','diagnostic_advisor'}.intersection(r['roles'])
    assert all(e.get('requested_model')==r['model'] and e.get('endpoint')=='https://api-cn.relaycore.cn/v1/responses' for e in req.values())
    versions=Counter(tuple(v.get(k) for k in ['returned_model','model_version','model_snapshot','system_fingerprint']) for v in ids.values())
    r['versions']=[dict(returned=k[0],version=k[1],snapshot=k[2],fingerprint=k[3],count=n) for k,n in versions.items()]
    if r.get('score') in (0,1):assert req and req.keys()==ids.keys()==ok.keys() and not r['stop']
    if a.exists():
        try:
            checks=[e for p in (a/'kz').glob('*.jsonl') for e in events(p) if e.get('event')=='delta_review_policy_loaded']
            r['review_verified']=bool(checks) and all(e.get('sourceHash')==V and e.get('policy')==dict(version=2,stallThreshold=3) for e in checks)
        except PermissionError:r['review_verified']=None
def status():
    out=[];lanes={}
    for lane in ['five']:
        d=H/lane
        p=get(d/'progress.json')
        lanes[lane]=dict(held=p.get('held'),updated=p.get('time'),complete=(d/'complete.json').exists(),pid=p.get('pid'))
        for c,b in zip(read(d/'checked.json')['jobs'],read(d/'delta.json')):
            assert c['row']==b['row']
            run=d/'runs'/c['job'];a=run/'parent/audit'
            z=get(run/'outcome.json')
            pin=get(a/'pair-identity.json')
            if pin:assert pin['source']==V and pin['experiment']==c['experiment'] and pin['roleConfig']['monitorEnabled'] is False
            if z.get('status')=='scored':
                assert z['environment']==b['environment'] and z['score']==read(a/'official.json')['score']
            r=dict(benchmark=c['row']['benchmark'],task=c['row']['task'],job=c['job'],source=pin.get('source'),old=b['old'],
                   baseline=b['score'],baseline_tokens=b['tokens'],baseline_regraded=b['regraded'],baseline_model=b['baseline_model'],model=read(d/'campaign.json')['model'],score=z.get('score'),
                   state=z.get('status','running' if run.exists() else 'pending'),reason=z.get('reason'))
            meters(r,a)
            out.append(r)
    assert len(out)==len({r['task'] for r in out})==25
    assert Counter(r['benchmark'] for r in out)==dict.fromkeys(['appworld','tb21','longcli','sweverified','swepro'],5)
    assert all(r['model']=='gpt-6.2-sol' for r in out)
    return dict(time=datetime.datetime.now(datetime.timezone(datetime.timedelta(hours=8))).isoformat(timespec='seconds'),
                lanes=lanes,states=dict(Counter(r['state'] for r in out)),rows=out)
if __name__=='__main__':print(json.dumps(status()))
