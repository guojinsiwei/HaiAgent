"""Matched continuation costs only, with Lite a fixed-history projection."""
from usage import D, A, sources, rows, byarm, count
import csv, json, gzip, statistics
arms=['delta_v4d','delta_v4','rb','high','eager']
parent=arms[0]
obs,keys=byarm(arms)
historic=[r for f in sources for r in json.loads(gzip.decompress((A/f).read_bytes()))['rows']]
graded=set.intersection(*[{(r['point'],r['repeat']) for r in historic if r['arm']==a} for a in arms])
assert len(graded)==98 and len(keys)==93 and len({k[0] for k in keys})==19
assert {obs[parent][k]['task'] for k in graded-keys}=={'pylint-dev__pylint-4661'}
for k in keys:
    assert len({tuple(obs[a][k][f] for f in ('task','cut','bench','observations')) for a in arms})==1
    for a in arms:
        v=obs[a][k]['versions']
        assert all(t[:6]==['https://api.deepseek.com/v1/chat/completions','deepseek-flash','deepseek-flash',None,None,'73542ed2c8053d571c85d712aa4ac397'] for t in v)
        assert {t[6] for t in v if t[7]=='solver'}=={1.3 if a in ('eager','high') else 1.2}
proj=json.loads((D/'replay-result.json').read_bytes())['rows']
lite={}
for r,x in zip([r for r in rows if r['arm']==parent],proj,strict=True):
    assert r['grade_sha']==x['grade_sha'] and r['score']==x['score']
    assert count([r])[1]['total']==x['original'] and x['checked']==x['requests']
    lite[r['point'],r['repeat']]=x

def metrics(label,sub,arm):
    base=parent if arm=='lite_projection' else arm
    selected=[obs[base][k] for k in sub]
    rs,total=count(selected)
    sol=rs['solver']
    delta=sum(lite[k]['net'] for k in sub) if arm!=base else 0
    points={k[0] for k in sub}
    def tokens(k):
        if arm!=base:return lite[k]['estimate']
        return count([obs[base][k]])[1]['total']
    return dict(scope=label,method=arm,n=len(sub),points=len(points),
        observed_passes=sum(r['score'] for r in selected) if arm==base else '',
        tokens=total['total']-delta,mean_per_run=round((total['total']-delta)/len(sub),2),
        equal_point_mean=round(statistics.mean(statistics.mean(tokens(k) for k in sub if k[0]==p) for p in points),2),
        solver_calls=sol['calls'],solver_input_mean=round((sol['hit']+sol['miss']-delta)/sol['calls'],2),
        solver_total=sol['total']-delta,compaction=rs['compaction']['total'],
        other_roles=total['total']-sol['total']-rs['compaction']['total'])
groups={'matched':keys,'all_passed_historically':[k for k in keys if all(obs[a][k]['score'] for a in arms)]}
for b in ('SWE','TB2.1','AppWorld'):
    groups[b]=[k for k in keys if lite[k]['bench']==b]
results=[metrics(label,sub,a) for label,sub in groups.items() for a in arms+['lite_projection']]
for a in arms[1:]:
    shared=[k for k in keys if lite[k]['score'] and obs[a][k]['score']]
    for b in ('all','SWE','TB2.1','AppWorld'):
        sub=[k for k in shared if b=='all' or lite[k]['bench']==b]
        if sub:
            results.extend(metrics('parent_and_'+a+'_passed_'+b,sub,c) for c in [a,parent,'lite_projection'])
with (D/'continuation-comparison.csv').open('w',encoding='utf-8-sig',newline='') as f:
    w=csv.DictWriter(f,fieldnames=results[0].keys())
    w.writeheader()
    w.writerows(results)
for row in results[:6]:print(row['method'],row['tokens'],row['mean_per_run'],row['equal_point_mean'])
