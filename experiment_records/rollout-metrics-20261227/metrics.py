"""No third-party packages. Pair on breakpoints, bootstrap whole breakpoints, no AI labels."""
import csv, gzip, json, random, math
from collections import defaultdict, Counter
from itertools import combinations
from pathlib import Path
from statistics import mean
HERE=Path(__file__).resolve().parent
ARMS=('delta_v4','rb','high','eager')

def write(name,rows):
    with (HERE/name).open('w',encoding='utf-8-sig',newline='') as f:
        w=csv.DictWriter(f,fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)

def load():
    items=json.loads(gzip.decompress((HERE/'features.json.gz').read_bytes()))['rows']
    allslots=defaultdict(dict)
    for x in items:
        z=allslots[(x['task'],x['repeat'])]
        assert x['arm'] in ARMS and x['arm'] not in z
        z[x['arm']]=x
    paired=defaultdict(dict)
    for (task,n),v in sorted(allslots.items()):
        if set(v)==set(ARMS):
            paired[task][n]=v
    for t,v in paired.items():
        assert len(v)>=2
        for field in ('bench','point','cut','observations'):
            assert len({x[field] for slot in v.values() for x in slot.values()})==1, (t,field)
    return paired,allslots

def representation(a,mode):
    flat={x for step in a for x in step}
    if mode=='target':return flat
    ops=[tuple(sorted(set(z.split(':')[0] for z in step))) for step in a]
    if mode=='op':return set(ops)
    if mode=='transition':return set(zip([('START',)]+ops,ops))
    raise ValueError(mode)

def jac(a,b):
    if not a or not b: raise ValueError('empty route')
    return 1.-len(a&b)/len(a|b)

def evaluate(data,cap=12,mode='target',strict=False):
    rows=[];pairs=[]
    for task,block in data.items():
        bench=next(iter(block.values()))['rb']['bench']
        keep=[n for n,v in block.items() if min(len(x['actions']) for x in v.values())>=(cap if strict else 1)]
        if len(keep)<2: continue
        for arm in ARMS:
            s=[block[i][arm] for i in keep]
            ps=[]
            for i,j in combinations(keep,2):
                u,v=block[i],block[j]
                w=min([cap]+[len(x['actions']) for x in list(u.values())+list(v.values())])
                a,b=u[arm],v[arm]
                d=jac(representation(a['actions'][:w],mode),representation(b['actions'][:w],mode))
                y,z=a['score'],b['score']
                ps.append(dict(bench=bench,task=task,arm=arm,i=i,j=j,window=w,yi=y,yj=z,D=d,P2=y*z,V=d*y*z))
            pairs.extend(ps)
            D=mean(p['D'] for p in ps)
            n=len(s);k=sum(x['score'] for x in s)
            P2=mean(p['P2'] for p in ps)
            V=mean(p['V'] for p in ps)
            assert math.isclose(P2,k*(k-1)/(n*(n-1))) and 0<=V<=P2
            rows.append(dict(bench=bench,task=task,arm=arm,n=n,success=k,pairs=len(ps),
                D=D,pass1=k/n,pass2=1-(n-k)*(n-k-1)/(n*(n-1)),P2=P2,V=V,
                success_distance=V/P2 if k>=2 else None,baseline=D*P2,residual=V-D*P2))
    return rows,pairs

def summarize(rows):
    groups={'All':rows,'SWE+TB':[x for x in rows if x['bench']!='AppWorld']}
    for b in ('SWE','TB2.1','AppWorld'):
        groups[b]=[x for x in rows if x['bench']==b]
    out=[]
    for b,subset in groups.items():
        support={t for t,k in Counter(r['task'] for r in subset if r['success']>=2).items() if k==4}
        for arm in ARMS:
            v=[x for x in subset if x['arm']==arm]
            if not v:continue
            w=[x['success_distance'] for x in v if x['task'] in support]
            out.append(dict(group=b,arm=arm,tasks=len(v),slots=sum(r['n'] for r in v),pairs=sum(r['pairs'] for r in v),
               **{k:mean(r[k] for r in v) for k in ('D','pass1','pass2','P2','V','baseline','residual')},
               both_success_support=len(w),D_success_common=mean(w) if w else None,
               multiple_success_tasks=sum(x['success']>=2 for x in v)))
    return out

def uncertainty(rows):
    rng=random.Random(2712)
    tasks=sorted({x['task'] for x in rows})
    strata=defaultdict(list)
    idx={(r['task'],r['arm']):r for r in rows}
    for i,t in enumerate(tasks):strata[idx[t,'rb']['bench']].append(i)
    draws=[sum((rng.choices(v,k=len(v)) for v in strata.values()),[]) for _ in range(10000)]
    out=[]
    for b in ARMS[1:]:
        for m in ('D','pass1','pass2','P2','V','residual'):
            diff=[idx[t,'delta_v4'][m]-idx[t,b][m] for t in tasks]
            y=sorted(sum(diff[i] for i in draw)/len(tasks) for draw in draws)
            out.append(dict(metric=m,delta_minus=b,estimate=mean(diff),lo=y[249],hi=y[9749],
                wins=sum(x>1e-9 for x in diff),ties=sum(abs(x)<=1e-9 for x in diff),losses=sum(x< -1e-9 for x in diff)))
    return out

def main():
    data,allslots=load()
    rows,pairs=evaluate(data)
    write('by_checkpoint.csv',rows)
    write('pairs.csv',pairs)
    summary=summarize(rows)
    write('summary.csv',summary)
    write('intervals.csv',uncertainty(rows))
    sensitivity=[]
    for cap,mode,strict in [(6,'target',False),(12,'target',False),(24,'target',False),
                            (12,'op',False),(12,'transition',False),(12,'target',True)]:
        stats,_=evaluate(data,cap,mode,strict)
        for x in summarize(stats):
            if x['group']=='All':
                sensitivity.append(dict(cap=cap,mode=mode,require_full=strict,**x))
    write('sensitivity.csv',sensitivity)
    print('Complete four-way slots:',sum(map(len,data.values())), 'scored branches:',sum(map(len,allslots.values())))
    print('All score counts', {a:sum(v[a]['score'] for b in data.values() for v in b.values()) for a in ARMS})
    report=[]
    for (t,n),v in sorted(allslots.items()):
        reason='missing score' if len(v)<4 else ('empty prefix' if not all(x['actions'] for x in v.values()) else 'ok')
        for a,x in sorted(v.items()):
            report.append(dict(task=t,cut=x['cut'],n=n,arm=a,score=x['score'],observations=x['observations'],folder=x['folder'],
                actions=x['total_actions'],window_available=len(x['actions']),primary=reason,trace_sha=x['trace_sha'],grade_sha=x['grade_sha']))
    write('branches.csv',report)
    for x in summary:
        print(x['group'],x['arm'],x['tasks'],x['slots'],x['pairs'],x['both_success_support'],x['multiple_success_tasks'],
              *(round(x[k]*100,2) if x[k]!=None else '-' for k in ('D','pass1','pass2','P2','V','D_success_common','residual')))
    versions=Counter()
    for block in data.values():
        for slot in block.values():
            for a,x in slot.items():
                for z in x['versions']:versions[(a,*z[:-1])]+=z[-1]
    version_keys=['arm','endpoint','requested','returned','version','snapshot','fingerprint','temperature','role']
    write('models.csv',[dict(zip(version_keys,k),requests=v) for k,v in versions.items()])

if __name__=='__main__': main()
