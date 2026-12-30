"""Audit executed features, not generated plans. No extra model calls or filtering on scores."""
import collections, itertools, statistics, gzip, json, sys, csv
from pathlib import Path
HERE=Path(__file__).resolve().parent
if not (HERE/'metrics.py').exists():
    sys.path.insert(0,str(HERE.parent/'rollout-metrics-20261227'))
from metrics import load, evaluate, ARMS, jac, representation
mean=statistics.mean

def save(name,rows):
    with (HERE/name).open('w',encoding='utf-8-sig',newline='') as f:
        writer=csv.DictWriter(f,fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)

def main():
    raw,_=load()
    blocks={t:{n:b for n,b in vs.items() if all(x['actions'] for x in b.values())} for t,vs in raw.items()}
    events=json.loads(gzip.decompress((HERE/'planning.json.gz').read_bytes()))
    records=[]
    for t,block in blocks.items():
        for n,b in block.items():
            d=b['delta_v4'];x=events[d['folder']]
            assert x['recon']==3 and x['planned'] and x['source']=='planner'
            records.append(dict(task=t,n=n,benchmark=d['bench'],blocked=x['gates'].get('semantic_reconnaissance_required',0),
                pending=x['gates'].get('semantic_initial_plan_pending',0),initial_candidates=x['first_candidates'],
                omitted=x['omitted'],first_blocked=x['blocked_first'],changed=x['first']!=x['accepted'],
                proposed=x['first'][0].split(':')[0],first_operation=','.join(sorted(set(z.split(':')[0] for z in d['actions'][0])))))
    assert len(records)==len(events)==143
    save('admission.csv',records)
    print('branches',len(records),'prelude blocked',sum(x['blocked']>0 for x in records),sum(x['blocked'] for x in records),
          'candidates',collections.Counter(x['initial_candidates'] for x in records),'omitted',sum(x['omitted'] for x in records),
          'first',collections.Counter(x['first_operation'] for x in records))
    ref,_=evaluate(raw)
    seen=[]
    for task,block in blocks.items():
        v=[events[b['delta_v4']['folder']] for b in block.values()]
        for k in ['first','accepted']:
            pairs=list(itertools.combinations([set(x[k]) for x in v],2))
            seen.append(dict(task=task,stage=k,branches=len(v),pairs=len(pairs),
                 distance=mean(jac(a,b) for a,b in pairs),equal=mean(a==b for a,b in pairs)))
    save('opening.csv',seen)
    print('first blocked',sum(x['first_blocked'] for x in records),'first changed',sum(x['changed']for x in records))
    for k in ['first','accepted']:
        print(k, *(mean(r[j]for r in seen if r['stage']==k) for j in ('distance','equal')))
    results=[];breakdown=[]
    for minimum,label in ((1,'all'),(4,'matched_4'),(12,'matched_12')):
        for arm in ARMS:
            task_stats=[]
            for t,block in blocks.items():
                pairs=[]
                for left,right in itertools.combinations(block.values(),2):
                    w=min(12,*(len(row['actions']) for row in [*left.values(),*right.values()]))
                    if w<minimum:continue
                    a,b=left[arm]['actions'][:w],right[arm]['actions'][:w]
                    def dist(start,end):
                        return jac(representation(a[start:end],'target'),representation(b[start:end],'target'))
                    obs=dict(first_equal=int(set(a[0])==set(b[0])),early=dist(0,3),full=dist(0,w),
                             solo=mean(len(representation(y,'target')) for y in (a,b)))
                    if minimum>=4:obs.update(later=dist(3,w),fourth_equal=int(set(a[3])==set(b[3])))
                    pairs.append(obs)
                if not pairs:continue
                m={k:mean(r[k] for r in pairs)for k in pairs[0]}
                if minimum==1:assert abs(next(x['D'] for x in ref if x['arm']==arm and x['task']==t)-m['full'])<1e-10
                task_stats.append(dict(task=t,pairs=len(pairs),**m))
                breakdown.append(dict(arm=arm,population=label,task=t,pairs=len(pairs),**m))
            s={key:mean(x[key]for x in task_stats) for key in m}
            out=dict(arm=arm,population=label,nodes=len(task_stats),pairs=sum(x['pairs']for x in task_stats),**s)
            print(label,arm,out['nodes'],out['pairs'],*(f'{k}={v:.4f}' for k,v in s.items()))
            results.append(out)
    for tab in (results,breakdown):
        for row in tab:
            for k in ['later','fourth_equal']:row.setdefault(k,'')
    save('comparison.csv',results)
    save('by_task.csv',breakdown)
    totals=[]
    for arm in ARMS:
        vals=[]
        for t,b in blocks.items():
            samples=[]
            for comb in itertools.combinations(b.values(),4):
                w=min(12,*(len(row['actions']) for slot in comb for row in slot.values()))
                signatures=[representation(i[arm]['actions'][:w],'target')for i in comb]
                samples.append((mean(map(len,signatures)),len(set.union(*signatures))))
            vals.append(tuple(map(mean,zip(*samples))))
        a,u=map(mean,zip(*vals))
        totals.append(dict(arm=arm,first=a,all_four=u,added=u-a))
    save('coverage.csv',totals)
if __name__=='__main__':main()
