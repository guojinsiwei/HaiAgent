from pathlib import Path as P
import json,time
root=P(__file__).resolve().parent
def read(p):return json.loads(p.read_bytes())
def rows(p):
    if p.exists():
        for l in p.read_bytes().splitlines(True):
            if l.endswith(b'\n') and l.strip():yield json.loads(l)
now=time.time()
def peak(intervals,begin):
    cur=best=0
    for t,change in sorted((t,sign) for start,stop in intervals if stop>=begin for t,sign in [(max(begin,start),1),(stop,-1)]):
        cur+=change
        best=max(cur,best)
    return best
lanes={}
alltimes=[]
for group,folder in [('repair','paired-five25-repair-20261218'),('v2','v2-fixed-five25-sol-20261218')]:
    d=root.parent/folder/'five'
    st=read(root/(group+'.progress.json'))
    assert st['api_slots']==8
    active=st['active']+st['previous_live']
    times=[]
    errors=[]
    ids=set()
    ready=0
    for r in (d/'runs').iterdir():
        a=r/'parent/audit'
        ledger=list(rows(a/'host-ledger.jsonl'))
        ends={x['lease']:x['time'] for x in reversed(ledger) if x['event'] in ('terminal','error','reconciliation_required','settled')}
        times.extend((x['time'],ends.get(x['lease'],now)) for x in rows(a/'transport81.jsonl') if x['phase']=='post')
        if (r/'outcome.json').exists():
            result=read(r/'outcome.json')
            if result['status']!='scored':errors.append([r.name,result.get('reason')])
        if r.name in active:
            ev=list(rows(a/'provider-events.jsonl'))
            ready+=int(any(x['event']=='settlement_accepted' for x in ev))
            ids.update(str(x.get('returned_model')) for x in ev if x['event']=='llm_identity')
    alltimes.extend(times)
    lanes[group]=dict(pid=st['pid'],age=round(now-st['time']),limit=st['api_slots'],old=len(st['previous_live']),new=len(st['active']),waiting=len(st['waiting']),held=st['held'],responding=ready,models=sorted(ids),errors=errors,peak_60s=peak(times,now-60))
print(json.dumps(dict(time=now,lanes=lanes,api_limit=sum(v['limit'] for v in lanes.values()),peak_60s=peak(alltimes,now-60))))
