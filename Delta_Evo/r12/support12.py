"""Trace the small number of actual score differences behind candidate programs."""
from collections import defaultdict,Counter
from learn12 import HERE,verified,compare,examples,metric,aliases,deltas,read,check,save,sha

def audit():
    d=verified(HERE)
    rows=d['rows'];names=d['features']
    stages=read(HERE/'artifacts/report.json')['clusters']
    groups=compare(rows)
    samples=examples(rows)
    _,lookup=aliases(samples,names,metric(names,samples,groups,True))
    paths=defaultdict(lambda:defaultdict(lambda:defaultdict(dict)))
    for r in rows:
        for p in r['points']:
            if not (p['kind']=='review' and p['action'] and p['route'] and p['window']):continue
            k=lookup.get((p['phase'],p['x']))
            if k:
                paths[k][r['task']][p['action']][r['trajectory']]=r['score']
    assignments={g['task'] for g,a,y in deltas(groups) if y}
    associations=set()
    by_cluster={}
    def rate(v):return sum(v.values())/len(v)
    for k,stats in stages.items():
        support={t:rate(v['pivot'])-rate(v['stay']) for t,v in paths[k].items()
                 if len(v)==2 and rate(v['pivot'])!=rate(v['stay'])}
        check(len(support)==stats['review_nonzero'],'support mismatch')
        if stats['reason']=='exploratory_review_only':
            associations.update(support)
            by_cluster[k]=support
    def describe(tasks):
        unique={r['task']:r for r in rows if r['task'] in tasks}
        return dict(tasks=len(tasks),groups=len({r['group'] for r in unique.values()}),
                    domains=Counter(r['domain'] for r in unique.values()))
    result=dict(model=sha(HERE/'artifacts/model.json'),different_assigned_outcomes=describe(assignments),
                different_review_associations=describe(associations),overlap=describe(assignments&associations),
                union=describe(assignments|associations),review_gap_by_task=by_cluster)
    save(HERE/'artifacts/support.json',result)
    print({k:v for k,v in result.items() if k!='review_gap_by_task'})

if __name__=='__main__':audit()
