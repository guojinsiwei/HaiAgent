"""Post hoc first substantive action codes. Inspect, not a fault hypothesis ground truth."""
from pathlib import Path
import itertools, json, statistics as st,random
from collections import Counter,defaultdict
def read(f):return json.loads(Path(f).read_bytes())
tasks=read('plan.json')['tasks']
codes=read('action-labels.json')
jobs=list(map(json.loads,Path('blind.jsonl').read_bytes().splitlines()))
keys=read('paired-keys.json')
arms=['fixed','ead','rb']
def interval(v):
    r=random.Random(42)
    a=sorted(sum(r.choices(v,k=len(v)))/len(v) for i in range(5000))
    return [round(x,3) for x in (st.mean(v),a[124],a[-125])]
def run():
    results={}
    for phase,labels in codes.items():
        raw=defaultdict(dict)
        for i,t in enumerate(tasks):
            rs=[q for q in jobs if q['index']==int(phase) and q['task']==t]
            assert len(rs)==len(labels[i])
            if len(rs)!=12:continue
            for a in arms:
                group=[(q['command'],l) for q,l in zip(rs,labels[i]) if keys[q['id']]==a and l!='-']
                assert sum(keys[q['id']]==a for q in rs)==4
                s=[l for _,l in group]
                # condition on two format-compliant proposals
                pairs=list(itertools.combinations(s,2))
                cmdpairs=list(itertools.combinations([c for c,l in group],2))
                raw[t][a]={'usable':len(s),'cmd':len(set(c for c,l in group)),
                    'routes':len(set(s)),'single':int(len(set(s))==1) if len(s)>=2 else None,
                    'cmd_diff2':st.mean(int(u!=v) for u,v in cmdpairs) if cmdpairs else None,
                    'diff2':st.mean(int(u!=v) for u,v in pairs) if pairs else None,
                    'coarse':len(set('A' if l in 'ABCDE' else 'T' if l=='U' else 'R' if l in 'PD' else l for l in s))}
        summary={}
        for k in ('usable','cmd','routes','cmd_diff2','diff2','single','coarse'):
            vals=[[v[a][k] for a in arms] for v in raw.values() if all(v[a][k]!=None for a in arms)]
            summary[k]=dict(n=len(vals),means=[round(st.mean(z),4) for z in zip(*vals)],
                ead=interval([v[1]-v[0] for v in vals]),rb=interval([v[2]-v[0] for v in vals]))
        results[phase]=dict(summary=summary,by_task=raw)
        print(phase,json.dumps(summary))
    Path('paired-audit.json').write_text(json.dumps(results,indent=2))
if __name__=='__main__':run()
