from score import *
from math import log2
def H(p):return -sum(x*log2(x) for x in p if x>0)
def compare():
    base=read('choice.jsonl')
    z=base+read('paraphrase.jsonl')+read('neutral.jsonl')
    check(z)
    assert len(z)==432
    allrows=[]
    for (name,state,order),rs in groups(z,lambda x:(x['task'],x['state'],x['order'])).items():
        assert len(rs)==4
        by={x['hint']:x for x in rs}
        assert len(set(tuple(x['menu']) for x in rs))==1
        for T in [0.3,1.0]:
            out=dict(task=name,state=state,order=order,T=T)
            for k,key in [('none',False),('note',True),('neutral','placebo'),('alt','paraphrase')]:
                v=distribution(by[key],T)
                out[k]=v[int(state=='changed')]
                out[k+'_entropy']=H(v)
            allrows.append(out)
    for name,rs in groups(base,lambda x:(x['task'],x['state'],x['hint'])).items():
        for j in range(6):assert set(x['menu'][j] for x in rs)==set(range(6))
    sensitivity=[]
    for (T,state),rs in groups(allrows,lambda x:(x['T'],x['state'])).items():
        for test,ref in [('note','none'),('note','neutral'),('alt','none')]:
            per_task=groups(rs,lambda x:x['task'])
            seq=[100*mean(x[test]-x[ref] for x in case) for case in per_task.values()]
            loo=[(sum(seq)-v)/5 for v in seq]
            sensitivity.append(dict(T=T,state=state,test=test,ref=ref,difference=mean(seq),low=min(loo),high=max(loo),positive=sum(v>0 for v in seq)))
    csvout('sensitivity.csv',sensitivity)
    print([(r['T'],r['state'],round(r['difference'],2)) for r in sensitivity if r['test']=='alt'])
    for T in [0.3,1.0]:
        s=[x for x in allrows if x['T']==T and x['state']=='changed']
        print(T,'entropy',mean(x['none_entropy'] for x in s))
        for k in ['note','alt']:
            pairs=[]
            for name,rs in groups([x for x in allrows if x['T']==T],lambda x:x['task']).items():
                v=[100*mean(x[k]-x['none'] for x in rs if x['state']==phase) for phase in ['early','stable','changed']]
                pairs.append(v)
            print(k,'strict',sum(a>0 and b>0 and c<0 for a,b,c in pairs),'diff',mean(c-b for a,b,c in pairs))
    z+=read('free.jsonl')
    print(Counter(r['runtime'] for r in z))
    print('truncated',sum(x['response']['done_reason']=='length' for x in read('free.jsonl')))
if __name__=='__main__':compare()
