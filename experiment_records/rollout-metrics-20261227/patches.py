"""SWE only. Cross-check traces with the change in edit coordinates from base.diff."""
import math
from collections import Counter
from itertools import combinations
from statistics import mean
from metrics import load, ARMS, jac, write

def coverage(h,n,k):
    assert 0<k<=n
    return sum(1-math.comb(n-count,k)/math.comb(n,k) for count in h.values())

def main():
    data,_=load()
    out=[]; common=[]
    for t,b in data.items():
        if next(iter(b.values()))['rb']['bench']!='SWE': continue
        for a in ARMS:
            v=[z[a] for z in b.values()]
            assert len({tuple(x['patch']['before']) for x in v})==1
            assert all(x['subtests'][1]==sum(x['patch']['before']) for x in v)
            for f in ('locations','files'):
                yes=[x for x in v if x['score']]
                no=[x for x in v if not x['score']]
                hist=Counter(tuple(x['patch'][f]) for x in yes if x['patch'][f])
                both=[]; active=[]; valid=[]; allsets=[]
                for x,y in combinations(v,2):
                    i=set(x['patch'][f]);j=set(y['patch'][f])
                    both.append(jac(i,j) if i and j else 0.)
                    if i and j:
                        active.append(both[-1])
                    valid.append(x['score']*y['score']*both[-1])
                    allsets.append(1-len(i&j)/len(i|j) if i or j else 0.)
                keep=[x[a] for x in b.values() if all(r['patch'][f] for r in x.values())]
                if len(keep)>1:
                    z=[(jac(set(x['patch'][f]),set(y['patch'][f])),x['score']*y['score']) for x,y in combinations(keep,2)]
                    common.append(dict(task=t,arm=a,kind=f,n=len(keep),pairs=len(z),D=mean(i for i,j in z),V=mean(i*j for i,j in z)))
                out.append(dict(task=t,arm=a,kind=f,n=len(v),success=len(yes),
                    missing_edit=sum(not x['patch'][f] for x in v),
                    success_without_edit=sum(not x['patch'][f] for x in yes),
                    partial_gain=sum(x['subtests'][0]>x['patch']['before'][0] for x in no),
                    loss=sum(x['subtests'][0]<x['patch']['before'][0] for x in no),
                    unique_success_sets=len(hist),expected_sets_5=coverage(hist,len(v),5),
                    D_both_edit=mean(both),D_nonempty=mean(active) if active else None,n_nonempty_pairs=len(active),D_incl_empty=mean(allsets),V=mean(valid)))
    write('swe_edits.csv',out)
    write('swe_common_edits.csv',common)
    for f in ('locations','files'):
        for a in ARMS:
            v=[x for x in out if x['arm']==a and x['kind']==f]
            print(f,a,[sum(x[k] for x in v) for k in
                   ('n','success','missing_edit','success_without_edit','partial_gain','loss','unique_success_sets')],
                   round(mean(x['expected_sets_5'] for x in v),4),*[round(mean(x[k] for x in v),5) for k in ('D_both_edit','D_nonempty','D_incl_empty','V')])

if __name__=='__main__':main()
