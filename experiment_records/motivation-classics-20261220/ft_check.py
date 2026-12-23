"""Follow-up when the eight-noun probe has different response lengths or repeats."""
from ft_common import *
from bank import singleton
from collections import Counter
import random

def check():
    lock=singleton('fourtemp-check')
    if (B/'qualified.json').is_file():return
    assert not held()
    proof=route_check()
    d=B/('temperature-recheck-'+CFG['group'])
    prompts=['Invent twelve distinct memorable six-letter lowercase fantasy words. Space separated. Only the words.',
             'List twelve varied lowercase identifiers you might use in a shell scripting exercise. Only single words separated by spaces.',
             'Suggest twelve creative unrelated lowercase nouns for a puzzle hunt. Only one line separated by spaces.']
    tests=[(j,i,t) for j in range(len(prompts)) for i in range(6) for t in (.3,1.,1.2)]
    random.Random(20261221).shuffle(tests)
    design=dict(prompts=prompts,tests=tests,cfg=CFG,criterion='Equal first six words, increase unique vocabulary and reduce average overlap for both high temperatures averaged over three prompts.')
    if not (d/'plan.json').exists():save(d/'plan.json',design)
    assert serial(read(d/'plan.json'))==serial(design)
    def one(job):
        j,i,t=job
        sub=d/f'{j}-{i}-{t}'
        if not (sub/'answer.json').exists():
            msgs=[dict(role='user',content=prompts[j])]
            c=Client(sub,'health','temperature-recheck',CFG,cap=.45)
            ans=c.ask(msgs,t,i,'temperature_check',160)
            save(sub/'answer.json',dict(words=re.findall('[a-z]+',ans.lower())[:6],t=t,j=j))
        return read(sub/'answer.json')
    with cf.ThreadPoolExecutor(4) as pool:rows=list(pool.map(one,tests))
    def block(j,t):
        w=[tuple(r['words'])for r in rows if r['j']==j and r['t']==t]
        assert len(w)==6 and all(len(s)==6 for s in w)
        return [len(set().union(*w)),sum(len(set(a)&set(b))for a,b in itertools.combinations(w,2))/15,len(set(w))]
    s={t:[block(j,t)for j in range(3)]for t in (.3,1.,1.2)}
    calls=[r for p in d.glob('*/physical.jsonl')for r in entries(p)if r['event']=='ok']
    result=dict(at=now(),source=sha((ROOT/'ft_common.py').read_bytes()),cfg=CFG,peer=proof['peer'],stats=s,
                models=sorted(set(r['returned']for r in calls)),fingerprints=Counter(str(r.get('fingerprint'))for r in calls),
                versions=Counter(str(r.get('version'))for r in calls),snapshots=Counter(str(r.get('snapshot'))for r in calls),
                test=str((d/'plan.json').relative_to(B)))
    print(result,flush=True)
    save(d/'result.json',result)
    for t in [1.,1.2]:
        if not all(sum(r[k] for r in s[t])*sign>sum(r[k] for r in s[.3])*sign for k,sign in [(0,1),(1,-1)]):
            raise Fault('temperature dispersion not confirmed')
    save(B/'qualified.json',result)
if __name__=='__main__':check()
