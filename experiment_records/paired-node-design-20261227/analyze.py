"""Evaluate equal-size sets of continuations using the earlier frozen metrics. Offline only."""
import sys, json, gzip, random, csv
from pathlib import Path
from statistics import mean
from itertools import combinations
from collections import Counter, defaultdict
HERE=Path(__file__).resolve().parent
PREV=HERE.parent/'rollout-metrics-20261227'
if not (HERE/'metrics.py').exists():sys.path.insert(0,str(PREV))
from metrics import load, evaluate, ARMS, representation, jac
def write(f,rows):
    with (HERE/f).open('w',encoding='utf-8-sig',newline='') as stream:
        w=csv.DictWriter(stream,fieldnames=list(rows[0]));w.writeheader();w.writerows(rows)

def expected(ids,outcomes,dist,k,lookup=None):
    # Exact within-node averages, not a simulation. The permutation benchmark keeps
    # the number of correct branches and all pair distances in a draw fixed.
    vals=[]
    for sample in combinations(ids,k):
        if lookup is not None:dist=lookup(sample)
        ok=tuple(i for i in sample if outcomes[i])
        def diam(s):
            return max((dist[i,j] for i,j in combinations(s,2)), default=0.)
        recover=int(bool(ok))
        both=int(len(ok)>=2)
        width=diam(ok)
        raw=diam(sample)
        null=mean(diam(z) for z in combinations(sample,len(ok))) if both else 0.
        assert -1e-9<=width<=both and width<=raw+1e-9
        vals.append(dict(recover=recover,two_success=both,diameter=raw,success_diameter=width,
                         null=null,excess=width-null,nonidentical=int(width>0)))
    return {key:mean(x[key] for x in vals) for key in vals[0]}

def estimate(d,k,cap,mode):
    _,pairs=evaluate(d,cap=cap,mode='target' if mode=='uniform' else mode)
    dist=defaultdict(dict)
    for r in pairs:dist[r['task'],r['arm']][r['i'],r['j']]=r['D']
    rows=[]
    for t,b in d.items():
        ids=sorted(i for i,v in b.items() if all(r['actions'] for r in v.values()))
        assert len(ids)>=k
        for a in ARMS:
            score={i:b[i][a]['score'] for i in ids}
            def common(sample):
                m=min([cap]+[len(b[i][arm]['actions']) for i in sample for arm in ARMS])
                sets={i:representation(b[i][a]['actions'][:m],'target') for i in sample}
                return {(i,j):jac(sets[i],sets[j]) for i,j in combinations(sample,2)}
            y=expected(ids,score,dist[t,a],k,common if mode=='uniform' else None)
            rows.append(dict(task=t,bench=b[ids[0]][a]['bench'],arm=a,n=len(ids),success=sum(score.values()),k=k,window=cap,mode=mode,**y))
    return rows

def summarize(rows):
    names=['recover','two_success','diameter','success_diameter','null','excess','nonidentical']
    for group in ('all','SWE','TB2.1','AppWorld','SWE+TB'):
        for a in ARMS:
            sub=[x for x in rows if x['arm']==a and (group=='all' or x['bench']==group or
                                          (group=='SWE+TB' and x['bench']!='AppWorld'))]
            yield dict(group=group,arm=a,nodes=len(sub),k=sub[0]['k'],window=sub[0]['window'],mode=sub[0]['mode'],
                       **{m:mean(x[m] for x in sub) for m in names})

def intervals(rows):
    rng=random.Random(2712)
    tasks=sorted({r['task'] for r in rows})
    idx={(r['task'],r['arm']):r for r in rows}
    strata=defaultdict(list)
    for i,t in enumerate(tasks):strata[idx[t,'rb']['bench']].append(i)
    samples=[sum((rng.choices(z,k=len(z)) for z in strata.values()),[]) for _ in range(10000)]
    for a in ARMS[1:]:
        for name in ['success_diameter','recover','two_success','excess']:
            diff=[idx[t,'delta_v4'][name]-idx[t,a][name] for t in tasks]
            z=sorted(sum(diff[i] for i in s)/len(tasks) for s in samples)
            yield dict(delta_minus=a,metric=name,difference=mean(diff),lo=z[249],hi=z[9749],
                       wins=sum(y>1e-9 for y in diff),ties=sum(abs(y)<=1e-9 for y in diff),losses=sum(y< -1e-9 for y in diff))

def allocate():
    data=json.loads(gzip.decompress((HERE/'node_snapshot.json.gz').read_bytes()))['data']
    allrows=[];plan=[]
    for r in data:
        base={k:v for k,v in r.items() if k!='candidates'}
        choices=[dict(**base,**q) for q in r['candidates']]
        if r['score']==1:
            # Randomness is keyed only on task, trace hash and position. No filtering on local errors.
            for x in choices:x['pick']='random'
        else:
            taken=[r['previous_step']]
            for side in ('later','earlier'):
                pool=[c for c in choices if c['relative']==side and c['signal'] in ('failed-test','exception')
                    and c['step']<r['external'] and min(abs(c['step']-j) for j in taken)>=3]
                if pool:
                    chosen=min(pool,key=lambda z:z['rank'])
                    chosen['pick']=side
                    taken.append(chosen['step'])
            plan.append(dict(**base,earlier=sum(x.get('pick')=='earlier' for x in choices),
                             later=sum(x.get('pick')=='later' for x in choices),
                             raw_hits=len(choices)))
        for c in choices:
            c.setdefault('pick','')
            allrows.append(c)
    write('failure_sources.csv',plan)
    write('screen.csv',allrows)
    chosen=[x for x in allrows if x['pick']]
    write('node_candidates.csv',chosen)
    overlap={x['task'] for x in chosen if x['score']} & {x['task'] for x in chosen if not x['score']}
    write('paired_pilot.csv',[x for x in chosen if x['task'] in overlap])
    print('Selected, unverified',Counter((x['benchmark'],x['pick']) for x in chosen))
    print('Failure sources with extra candidates',sum(bool(x['later']+x['earlier']) for x in plan))
    print('Passed sources, unique tasks',len({(x['benchmark'],x['task']) for x in chosen if x['score']}))
    print('Same tasks in both cohorts',len({(x['benchmark'],x['task']) for x in chosen if x['score']} &
                                         {(x['benchmark'],x['task']) for x in plan}))
    print('Same tasks by bench',Counter(b for b,_ in {(x['benchmark'],x['task']) for x in chosen if x['score']} &
                                         {(x['benchmark'],x['task']) for x in plan}))
if __name__=='__main__':
    data,_=load()
    sensitivity=[]
    for k,w,m in [(4,12,'target'),(2,12,'target'),(3,12,'target'),(4,6,'target'),(4,24,'target'),
                  (4,12,'op'),(4,12,'transition'),(4,12,'uniform')]:
        est=estimate(data,k,w,m)
        summary=list(summarize(est))
        if not sensitivity:
            write('by_node.csv',est);write('main.csv',summary);write('intervals.csv',list(intervals(est)))
        sensitivity.extend(summary[:4])
        for r in summary[:4]:print(k,w,m,r['arm'],*(round(r[key],4)for key in ('recover','two_success','success_diameter','excess')))
    write('sensitivity.csv',sensitivity)
    allocate()
