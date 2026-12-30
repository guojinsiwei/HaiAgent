"""Read-only. Run from the pilot directory on example-host, with python3 -B paired.py."""
import json, collections
from pathlib import Path
B=Path.cwd()
def read(p):return json.loads(p.read_bytes())
def lines(p):
    if not p.exists():return []
    return [json.loads(x) for x in p.read_bytes().splitlines(keepends=True) if x.endswith(b'\n')]
design=read(B/'design.json')
assert design['id']=='5463d9479b1a063e244736322b18d3012b2dd37ab2064c6a33883c3ab08b918f'
def summary(d,ctl):
    p=lines(d/'physical.jsonl')
    r=[x for x in p if x['event']!='start']
    good=[x for x in r if x['event']=='ok']
    s=[x for x in good if x['role']=='solver']
    q=next((d/'audit/device/kz').glob('*.jsonl'),None)
    events=lines(q) if q else []
    counts=collections.Counter(x['event'] for x in events)
    tokens=sum(x.get('tokens',0) for x in r)
    total_in=sum(x.get('usage',{}).get('prompt_tokens',0) for x in r)
    marks=[]
    step=0
    for e in events:
        if e['event']=='request_admitted' and e['role']=='solver':step+=1
        if e['event'] in ('completion_intent','critic_checks_unavailable','critic_protocol_error','critic_unavailable'):
            marks.append([step,e['event']])
    if (d/'result.json').is_file():
        state='graded'
        result=read(d/'result.json')
        assert read(d/'audit/official.json')['score']==result['score'] and result['tokens']==tokens
        assert result['point']==ctl['point'] and read(d/'audit/device/identity.json')['observations']==ctl['observations']
        assert all(x['requested']==x['returned']==design['cfg']['model'] and x['group']==design['cfg']['group']
            and x['route']['peer']==design['peer'] and not x['route']['fallback']
            and x['temperature']==(ctl['temperature'] if x['role']=='solver' else .3) for x in good)
        score=result['score']
    else:
        score=None
        state='interrupted' if (d/'engineering.json').exists() else 'running'
    return dict(state=state,score=score,known_tokens=tokens,known_input=total_in,
        unmetered=sum(bool(x.get('unknown')) for x in r),posts=sum(x['event']=='start' for x in p),
        ok=len(good),solver=len(s),solver_input=sum(x['usage']['prompt_tokens'] for x in s),
        folded=sum('folded' in x for x in events),tools=counts['tool_admitted'],marks=marks,
        versions=[json.loads(v) for v in sorted(set(json.dumps([x.get(k)for k in
            ('provider','group','requested','returned','version','snapshot','fingerprint')]) for x in r))])
pairs=[]
rows=[]
reference=B.parent/'flow-guank5-20261228'
jobs=read(B/'start.json')['jobs']
assert design['seed_parent']==read(reference/'design.json')['id']
for c in design['controls']:
    base=summary(B.parent/'hard-fork-relay-20261224'/c['path'],c)
    assert (base['score'],base['known_tokens'])==(c['score'],c['tokens'])
    j,=[j for j in jobs if j['point']==c['point']]
    fd,=[f/j['seedJob'] for f in (reference/'runs',reference/'recovery-02') if (f/j['seedJob']/'result.json').is_file()]
    flow=summary(fd,c)
    trials=[folder/j['id'] for folder in [B/'runs',*sorted(B.glob('recovery-*'))] if (folder/j['id']/'job.json').exists()]
    attempts=[]
    for d in trials:
        jj=read(d/'job.json')
        assert jj['id']==j['id'] and jj['experiment']==design['id'] and jj['source']==design['source']
        if (d/'audit/device/identity.json').exists():
            lite=read(d/'audit/device/identity.json')
            assert lite['source']==design['source'] and lite['observations']==c['observations']
            assert lite['config']['branchSeed']==read(fd/'audit/device/identity.json')['config']['branchSeed']
        attempts.append(summary(d,c))
    grades=[x for x in attempts if x['state']=='graded']
    assert len(grades)<=1
    if grades:pairs.append((base,flow,grades[0]))
    rows.append(dict(task=c['task'],cut=c['cut'],temperature=c['temperature'],repeat=c['repeat'],v4=base,flow=flow,lite=attempts))
def sums(group):
    return {k:sum(x[k] for x in group) for k in ('score','known_tokens','solver','solver_input','tools')}
from datetime import datetime,timezone
print(json.dumps(dict(as_of=datetime.now(timezone.utc).isoformat(),plan=design['id'],paired=len(pairs),
    v4=sums([p[0] for p in pairs]),flow=sums([p[1] for p in pairs]),lite=sums([p[2] for p in pairs]),
    rows=rows),indent=2,ensure_ascii=True))
