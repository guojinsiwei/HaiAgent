"""Rotation-matched contrasts for incomplete panels. Descriptive paired sign-flips."""
from twins_analyze import *
def run_matched(report):
    rows=report["rows"]+report["incomplete"]
    idx={(r['pair'],r['hint'],r['rep'],r['arm']):r for r in rows}
    assert len(idx)==288
    def evaluate(arms,phase):
        sets=defaultdict(list)
        for k,u,j in itertools.product(range(9),range(2),range(4)):
            block=[idx[k,u,j,a]for a in arms]
            assert len({tuple(q['order']) for q in block})==1
            if not all(len(q['decisions'])>phase and all(q['decisions'][:phase+1]) for q in block):continue
            sets[k,u].append(block)
        units=[i for i in range(9)if sets[i,0]and sets[i,1]]
        def one(r):
            x=r['decisions'][phase];v=r['answer'];u=r['hint']
            return dict(width=len(x),both=int(u in x and v in x),witnessed=int(u in x)+int(v in x),
                        others=sum(y>=2 for y in x),prior_first=int(x[0]==u),prior=int(u in x),
                        other_viable=int(v in x),other_first=int(x[0]==v),lost=int(v not in r['decisions'][0] and v not in x))
        data={}
        for i in units:
            for n,a in enumerate(arms):
                perdir=[]
                for u in (0,1):
                    obs=[one(v[n]) for v in sets[i,u]]
                    perdir.append({f:mean(z[f] for z in obs)for f in obs[0]})
                data[i,a]={f:mean(z[f] for z in perdir)for f in perdir[0]}
        fields=list(next(iter(data.values())))
        av={a:{f:round(mean(data[i,a][f]for i in units),4)for f in fields}for a in arms}
        deltas={}
        for a,b in [('verified','none'),('verified','example'),('bank','none'),('example','none')]:
            if a not in arms or b not in arms:continue
            deltas[a+'-'+b]={f:interval([round(data[i,a][f]-data[i,b][f],7)for i in units])for f in fields}
        return dict(units=units,blocks=sum(len(sets[i,u]) for i in units for u in [0,1]),av=av,contrasts=deltas,by_pair={i:{a:data[i,a]for a in arms}for i in units})
    return {str(phase):{'+'.join(arms):evaluate(arms,phase)for arms in [ARMS,['none','verified'],['none','bank'],['example','verified']]}for phase in (0,1)}
if __name__=='__main__':
    d=Path('twins01')
    s=run_matched(json.loads((d/'results.json').read_bytes()))
    (d/'matched.json').write_text(json.dumps(s,indent=2))
    for phase in s:
        full=s[phase]['+'.join(ARMS)]
        print(phase,full['blocks'],full['units'])
        for a in ARMS:print(a,full['av'][a])
        for c,v in full['contrasts'].items():
            print(c,[f"{f} {v[f]['delta']} {v[f]['ci']} {v[f]['sign_flip']}" for f in (['width','both','prior_first','other_viable'] if phase=='0' else ['other_first','other_viable'])])

