"""Read-only. Run from the pilot directory on example-host, with python3 -B paired.py."""
import json, collections
from pathlib import Path
B=Path.cwd()
def read(p):return json.loads(p.read_bytes())
def lines(p):
    if not p.exists():return []
    return [json.loads(x) for x in p.read_bytes().splitlines(keepends=True) if x.endswith(b'\n')]
design=read(B/'design.json')
assert design['id']=='10ac10ac5e07ea1bd425e40bf0dcdbf15eed33907722af5faecb97cac588a57b'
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
for c in design['controls']:
    base=summary(B.parent/'hard-fork-relay-20261224'/c['path'],c)
    assert (base['score'],base['known_tokens'])==(c['score'],c['tokens'])
    dirs=[p.parent for name in ('runs','recovery-02') for p in (B/name).glob('*/job.json') if read(p)['task']==c['task']]
    attempts=[summary(d,c) for d in dirs]
    grades=[x for x in attempts if x['state']=='graded']
    assert len(grades)<=1
    if grades:pairs.append([base,grades[0]])
    rows.append(dict(task=c['task'],cut=c['cut'],temperature=c['temperature'],repeat=c['repeat'],v4=base,flow=attempts))
def sums(group):
    return {k:sum(x[k] for x in group) for k in ('score','known_tokens','solver','solver_input','tools')}
print(json.dumps(dict(plan=design['id'],paired=len(pairs),v4=sums([u for u,v in pairs]),
        flow=sums([v for u,v in pairs]),rows=rows),indent=2,ensure_ascii=True))
