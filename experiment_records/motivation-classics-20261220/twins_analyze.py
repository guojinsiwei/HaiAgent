"""Aggregate decisions locally. Units are symptom families, not calls or rotations."""
import itertools,statistics,math,json,random
from collections import Counter,defaultdict
from pathlib import Path
from twins_data import CASES
from statistics import mean
ARMS=['none','example','verified','bank']
def metrics(rows):
    def one(r):
        pre,post=r['decisions'];hint,gold=r['hint'],r['answer']
        assert hint+gold==1
        return dict(width=len(pre),both=int(0 in pre and 1 in pre),historical=int(hint in pre),alternative=int(gold in pre),
                prior_first=int(pre[0]==hint),alternative_first=int(pre[0]==gold),
                after_width=len(post),after_keep=int(gold in post),after_first=int(post[0]==gold),
                reopened=int(gold not in pre and gold in post),lost=int(gold not in pre and gold not in post),
                after_prior_first=int(hint==post[0]),support=int(0 in pre)+int(1 in pre))
    tt=list(map(one,rows))
    out={k:mean(r[k] for r in tt) for k in tt[0]}
    out['unique_first']=mean(len({r['decisions'][0][0] for r in rows if r['hint']==i})for i in [0,1])
    return out
def interval(xs):
    n=len(xs);s=abs(sum(xs));rng=random.Random(387)
    samples=sorted(sum(rng.choices(xs,k=n))/n for i in range(6000))
    p=mean(int(abs(sum(x*y for x,y in zip(xs,signs)))>=s-1e-9)for signs in itertools.product([1,-1],repeat=n))
    return dict(delta=round(mean(xs),5),ci=[round(samples[i],5) for i in [149,5849]],sign_flip=round(p,5),
                pair_signs=[sum(x>0 for x in xs),sum(x==0 for x in xs),sum(x<0 for x in xs)])
def run(rows):
    idx={(r['pair'],r['hint'],r['rep'],r['arm']):r for r in rows}
    assert len(idx)==len(rows)
    bad=[key for key,r in idx.items()if not all(r['decisions']) or len(r['decisions'])!=2]
    keys=[(i,u,j)for i in range(len(CASES))for u in (0,1)for j in range(4) if all((i,u,j,a) in idx and (i,u,j,a) not in bad for a in ARMS)]
    for k in keys:
        assert len({tuple(idx[k+(a,)]['order'])for a in ARMS})==1
    pairs=[i for i in range(len(CASES)) if sum(k[0]==i for k in keys)==8]
    assert pairs
    m={a:[metrics([idx[k+(a,)]for k in keys if k[0]==i]) for i in pairs] for a in ARMS}
    fields=list(m['none'][0])
    overall={a:{f:round(mean(x[f]for x in m[a]),5)for f in fields}for a in ARMS}
    comparisons={a+'-'+b:{f:interval([x[f]-y[f]for x,y in zip(m[a],m[b])])for f in fields}
                for a,b in [('verified','none'),('verified','example'),('bank','none'),('example','none')]}
    result=dict(total=len(rows),invalid=bad,complete_quartets=len(keys),families=pairs,averages=overall,contrasts=comparisons,by_pair=m)
    print('families',pairs,'matched',len(keys),'invalid',bad[:6])
    for a in ARMS:print(a,overall[a])
    for k,v in comparisons.items():
        print(k,[(f,v[f]['delta'],v[f]['ci'],v[f]['sign_flip'])for f in ['width','both','alternative','prior_first','after_first']])
    return result
if __name__=='__main__':
    d=Path('twins01')
    rows=json.loads((d/'results.json').read_bytes())['rows']
    (d/'analysis.json').write_text(json.dumps(run(rows),indent=2))

