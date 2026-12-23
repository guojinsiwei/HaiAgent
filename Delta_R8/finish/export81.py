"""Read-only compact paired results. No instructions, commands or credentials exported."""
from collections import Counter
import json
from combine81 import collect,summary,read,ROOT,REPAIR,budget81
from guard81 import path
def export():
    waves=collect(require_full=True)
    rows=sum(waves,[])
    info=summary(rows)
    info['exclude_mypy_sensitivity']=summary([r for r in rows if r['control']['job']!=budget81.ID])['all']
    info['cohort']='training after official regrade and replacement of engineering failures'
    info['roles']={}
    details=[]
    for i,b in enumerate(waves,1):
        for r in b:
            a=r['control'];z=r['candidate']
            details.append(dict(batch=i,domain=r['domain'],task=r['task'],group=r['group'],
                control_score=a['score'],candidate_score=z['score'],
                control_tokens=a['tokens'],candidate_tokens=z['tokens'],delta=z['tokens']-a['tokens'],
                assigned=z['action'],actual=z.get('actual'),cited=z.get('cited'),observed=z.get('observed'),
                reviewed=z.get('reviewed'),route=z.get('route'),linked=path(z),
                control_job=a['job'],candidate_job=z['job'],control_experiment=a['experiment'],
                candidate_experiment=z['experiment'],regraded=a['job']==budget81.ID,
                replacement='control' if a['job'] in REPAIR else 'candidate' if z['job'] in REPAIR else ''))
    for role in ('control','candidate'):
        selected=[r[role] for r in rows]
        ctr=Counter()
        for arm in selected:
            for v in arm['versions']:
                ctr[tuple(v.get(k) for k in ('role','endpoint','requested','returned','version','snapshot','fingerprint'))]+=v['count']
        info['roles'][role]=dict(physical_tokens=sum(a['physical'] for a in selected),
            logical_tokens=sum(a['tokens'] for a in selected),physical_requests=sum(ctr.values()),
            models=[dict(role=k[0],endpoint=k[1],requested=k[2],returned=k[3],version=k[4],snapshot=k[5],fingerprint=k[6],requests=count)
                    for k,count in ctr.items()])
    info['stages']={k:sum(bool(x[k]) for x in details) for k in ('actual','cited','observed','reviewed','linked')}
    info['original_errors_excluded_from_comparison']=dict(
        unsettled_requests=len(REPAIR),settled_tokens=sum(a['old_physical'] for a in read('old-attempts.json')))
    info['mypy_grade']={k:v for k,v in read('mypy-official.json').items() if k in (
        'patch_sha256','requests','tools','added_requests','added_physical','tokens','score','scope','experiment','report_sha256','official_sha256')}
    for i in (1,2,3):
        f=ROOT/f'completed-g{i}.json'
        if f.exists():
            m=read(f)
            info['guard_generation_'+str(i)]=dict(paired=m['audit']['paired'],rules=m['rules'],fixed=m['fixed'],
                reasons=dict(Counter(c['result'] for c in m['audit']['candidates'])))
    return dict(summary=info,rows=details)
if __name__=='__main__':print(json.dumps(export(),ensure_ascii=True))
