"""Merge exact same-model scores; preserve failed attempt records, never count them twice."""
import json,sys,subprocess,time
from pathlib import Path as P
root=P(__file__).resolve().parent
def read(p):return json.loads(p.read_bytes())
def events(p):
    if p.exists():
        for l in p.read_bytes().splitlines(True):
            if l.endswith(b'\n') and l.strip():yield json.loads(l)
state={};scores={};restarts=[]
for arm,batch in [('delta','paired-five25-repair-20261218'),('v2','v2-fixed-five25-sol-20261218')]:
    parent=root.parent/batch
    old=json.loads(subprocess.check_output([sys.executable,'-B',parent/'report.py'],cwd=parent))
    for r in old['scored']:
        key=(r['label'],r['task'])
        assert key not in scores
        scores[key]=r
    for r in old['rows']:
        if r['state']!='scored':state[r['label'],r['benchmark']+':'+r['task']]=r['state']
    d=root/arm/'five'
    for c in read(d/'checked.json')['jobs']:
        key=(arm,c['row']['id'])
        assert key not in scores and c['label']==arm and state[key]=='error'
        r=d/'runs'/c['job'];a=r/'parent/audit'
        z=read(r/'outcome.json') if (r/'outcome.json').exists() else {}
        state[key]=z.get('status','running' if r.exists() else 'queued')
        j=read(r/'parent/job.json') if (r/'parent/job.json').exists() else {}
        assert not j or (j['source']==c['behavior'] and all(j['prefix_'+k]==0 for k in ('tokens','requests','spent','seconds')))
        w=list(events(a/'transport81.jsonl'))
        m=list(events(a/'provider-events.jsonl'))
        identity=[x for x in m if x.get('event')=='llm_identity']
        versions=list(set(tuple(x.get(k) for k in ('returned_model','model_version','model_snapshot','system_fingerprint')) for x in identity))
        policy=[x.get('policy') for p in (a/'kz').glob('*.jsonl') for x in events(p) if x.get('event')=='delta_review_policy_loaded'] if arm=='v2' else []
        if policy:assert all(x==dict(version=2,stallThreshold=3) for x in policy)
        restarts.append(dict(arm=arm,task=key[1],state=state[key],score=z.get('score'),error=z.get('reason'),zero_prefix=bool(j),
              policy_verified=bool(policy) if arm=='v2' else None,pings=sum(e['phase']=='h2_ack' for e in w),posts=sum(e['phase']=='post' for e in w),
              settled=sum(e['event']=='settlement_accepted' for e in m),versions=versions,audit=str(a)))
        if state[key]=='scored':
            t=read(a/'pair-transport.json')
            assert t['ok'] and not t['unsettled'] and t['task']==key[1]
            assert t['versions'] and all(v['returned']==v['requested']=='gpt-6.2-sol' for v in t['versions'])
            assert z['score']==read(a/'official.json')['score'] in (0,1)
            scores[key]=dict(label=arm,task=key[1],score=z['score'],tokens=t['tokens'],versions=t['versions'],audit=str(a))
assert len(scores.keys()|state.keys())==75
arms=['delta','v2','v3']
paired=set.intersection(*({t for l,t in scores if l==arm} for arm in arms))
common={t for t in paired if all(scores[arm,t]['score']==1 for arm in arms)}
summary={arm:dict(scored=sum(l==arm for l,t in scores),passed=sum(scores[l,t]['score'] for l,t in scores if l==arm),
    paired_pass=sum(scores[arm,t]['score'] for t in paired),paired_tokens=sum(scores[arm,t]['tokens'] for t in paired),
    common_tokens=sum(scores[arm,t]['tokens'] for t in common)) for arm in arms}
print(json.dumps(dict(time=time.time(),restarts=restarts,paired=len(paired),common=len(common),summary=summary,
   remaining=[(a,t,v) for (a,t),v in state.items() if (a,t) not in scores],scored=list(scores.values()))))
