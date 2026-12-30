"""Recreate the report's complete-triplet cohort and matched first-probe counts."""
import collections, csv, itertools, json, math, statistics, hashlib
from pathlib import Path
here=Path(__file__).resolve().parent
src=here.parents[1]/'experiment_records'
sources={}
def rows(name):
    f=src/name
    sources[name]=hashlib.sha256(f.read_bytes()).hexdigest()
    return list(csv.DictReader(f.open(encoding='utf-8-sig',newline='')))
arms=('delta_v4','rb','high')
swe=rows('swe-verified-r2-extra5-20261224/paired-100.csv')
traces=rows('exploration-20261225/branches.csv')
other=rows('fork-audit-1225/paired.csv')
labels=rows('exploration-20261225/diversity.csv')
summaries=rows('exploration-20261225/summary.csv')
pairs=collections.defaultdict(dict)
names={}
for x in swe:
    t=x['task']
    names[t]='SWE-Verified'
    for a in arms:
        if x[a] in ('0','1'):pairs[t,x['n']][a]=int(x[a])
for x in other:
    t=x['task']
    names[t]=x['bench']
    key=t,x['repeat']
    assert x['arm'] not in pairs[key]
    pairs[key][x['arm']]=int(x['score'])
valid={k:[p[a] for a in arms]for k,p in pairs.items()if set(p)==set(arms)}
assert len(valid)==146 and len(names)==20
detail=[]
for t,b in names.items():
    aligned=[r for (k,n),r in valid.items() if k==t]
    detail.append((b,t,len(aligned),*[sum(z)for z in zip(*aligned)]))
def summary(z):
    return [sum(x[k]for x in z)for k in range(2,6)]
assert summary(detail)==[146,54,48,39]
agg={b:summary([i for i in detail if i[0]==b])for b in dict.fromkeys(names.values())}
direction=[]
for a in arms:
    grouped=collections.defaultdict(list)
    for x in traces:
        if x['arm']!=a:continue
        assert int(x['official'])==valid[x['task'],x['n']][arms.index(a)]
        grouped[x['task']].append(x)
    tuples=[(i,j)for g in grouped.values() for i,j in itertools.combinations(g,2)]
    probes=[(i,j)for i,j in tuples if i['matched_category']==j['matched_category']=='P']
    dist=sum(i['matched_direction']!=j['matched_direction'] for i,j in probes)
    allx=[r for g in grouped.values()for r in g]
    s=next(r for r in summaries if r['arm']==a and r['scope']=='total')
    ds=next(r for r in labels if r['arm']==a and r['scope']==r['task']=='total')
    assert (len(tuples),len(probes),dist)==tuple(int(ds[k]) for k in ('pairs','both_probes','distinct_probes'))
    cat=collections.Counter(x['matched_category']for x in allx)
    assert len(allx)==97 and cat['P']==int(s['P']) and len(allx)-cat['0']==int(s['new'])
    direction.append((a,cat['P'],len(allx)-cat['0'],dist,len(probes),len(tuples)))
for (task,n),r in valid.items():
    if names[task]=='SWE-Verified':
        group=[t for t in traces if t['task']==task and t['n']==n]
        assert len(group)==3 and len({t['source_prefix']for t in group})==1
assert [i[3]for i in direction]==[69,91,30]
assert summary([r for r in detail if not r[1].endswith(('7324','6599'))])==[128,39,40,31]
def cover(z):
    return [sum(i[a]>0 for i in z)for a in (3,4,5)]
assert cover(detail)==[13,13,12]
def vs(a):
    return [sum((1 if x[3]>x[a] else -1 if x[3]<x[a] else 0)==s for x in detail) for s in (1,0,-1)]
assert vs(4)==[4,13,3] and vs(5)==[9,10,1]
M=[statistics.mean(i[a]/i[2]for i in detail)for a in (3,4,5)]
out=dict(summary=agg,details=detail,metrics=direction,coverage=cover(detail),macro=M,files=sources)
(here/'audit.json').write_text(json.dumps(out,indent=2,ensure_ascii=False),encoding='utf-8')
if __name__=='__main__':print(agg,direction,M)
