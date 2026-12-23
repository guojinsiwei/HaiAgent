"""Post hoc annotation audit, including the original eligible-pair endpoint."""
from analyze_live import H,read,csvout
from statistics import mean
from collections import defaultdict,Counter
from itertools import combinations
import random,json

def analyze(z):
    valid=[r for r in z if r['command']]
    def breadth(pair,ls):
        return len({v['label'][1]for v in pair if v['label'][0]in ls})
    stats={'sampled':len(z),'valid':len(valid),'unique':len(set(r['command']for r in valid)),
           'targeted':sum(r['label'].startswith('d')for r in valid),'directions':breadth(valid,'pd'),
           'targets':breadth(valid,'d'),'distinct2all':mean(breadth(pair,'d') for pair in combinations(z,2))}
    if len(valid)>=2:
        pairs=list(combinations(valid,2))
        stats.update(cmd_diff=mean(int(x['command']!=y['command'])for x,y in pairs),
          dir_diff=mean(int(breadth(pair,'pd')==2)for pair in pairs),
          breadth_two_valid=mean(breadth(pair,'d')for pair in pairs),
          dir_count=mean(breadth(pair,'pd')for pair in pairs),
          two_tests=mean(int(breadth(pair,'d')==2) for pair in pairs),
          same_dir_new_cmd=mean(int(x['command']!=y['command'] and x['label'][0]in 'pd' and y['label'][0]in 'pd' and x['label'][1]==y['label'][1])for x,y in pairs))
    return stats
def contrast(v):
    r=random.Random(20261220);m=len(v)
    b=sorted(sum(r.choices(v,k=m))/m for _ in range(10000))
    return dict(n=m,mean=mean(v),lo=b[249],hi=b[9749],positive=sum(i>1e-10 for i in v),negative=sum(i< -1e-10 for i in v))
def run():
    s=read('forks.json')
    arms=s['arms']
    assert arms==['fixed','ead','delta','delta_ead']
    annot={}
    for f in sorted(H.glob('fork_*.json')):
        r=read(f.name);assert not (annot.keys()&r.keys());annot.update(r)
    mapping=read('map.json')
    assert set(mapping)==set(annot),set(mapping)^set(annot)
    by={v['blind']:v for v in s['rows']};assert len(by)==len(s['rows'])
    grouped=defaultdict(list);labeled=[]
    for key,ids in sorted(mapping.items()):
        task=annot[key]
        tags=task['labels'].split()
        assert len(tags)==len(ids),(key,len(tags),len(ids))
        for seq,(uid,l) in enumerate(zip(ids,tags),1):
            v=by[uid]
            assert (not v['command'])==(l=='-'),(key,seq,l,v['command'][:25])
            assert l in ('o','-')or (len(l)==2 and l[0]in 'pd' and l[1] in task['routes']),(key,seq,l)
            row=dict(**v,key=key,position=seq,label=l,direction=task['routes'].get(l[-1],''))
            grouped[key,v['arm']].append(row)
            labeled.append({k:y for k,y in row.items() if k!='command'})
    rows=[]
    for (key,a),z in grouped.items():
        assert len(set(x['draw']for x in z))==len(z)
        rows.append(dict(key=key,task=z[0]['task'],step=z[0]['index']+1,arm=a,**analyze(z)))
    csvout('fork_labels.csv',labeled)
    columns=dict.fromkeys(k for v in rows for k in v)
    csvout('fork_metrics.csv',[dict(columns,**r)for r in rows])
    summary={}
    for step in (1,6):
        complete={r['task'] for r in rows if r['step']==step and r['sampled']==4}
        group={t:{r['arm']:r for r in rows if r['task']==t and r['step']==step} for t in sorted(complete)}
        assert all(len(g)==4 and all(r['sampled']==4 for r in g.values())for g in group.values())
        section=summary[step]={}
        for k in ('cmd_diff','dir_diff','dir_count','breadth_two_valid','same_dir_new_cmd','two_tests','distinct2all','valid','targets'):
            ls=[g for g in group.values()if all(k in g[a]for a in arms)]
            f=[g['fixed'][k] for g in ls];e=[g['ead'][k]for g in ls]
            d=[g['delta'][k] for g in ls];de=[g['delta_ead'][k]for g in ls]
            section[k]=dict(means={a:mean(g[a][k]for g in ls) for a in arms},
                plus_at_ead=contrast([x-y for x,y in zip(de,e)]),
                plus_at_low=contrast([x-y for x,y in zip(d,f)]),
                ead_vs_fixed=contrast([x-y for x,y in zip(e,f)]),
                interaction=contrast([(x-y)-(u-v) for x,y,u,v in zip(de,e,d,f)]))
            plus=section[k]['plus_at_ead']
            print(step,k,len(ls),*[round(x,3)for x in section[k]['means'].values()],'diff CI',*[round(plus[z],3)for z in ['mean','lo','hi']])
    (H/'fork_summary.json').write_text(json.dumps(dict(results=summary,versions=s['versions']),indent=2))
if __name__=='__main__':run()
