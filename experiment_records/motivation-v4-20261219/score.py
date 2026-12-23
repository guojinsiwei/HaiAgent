"""Analyze offline data, including response-ID and input revalidation. Python 3.12."""
import json,math,statistics,csv,re,itertools,hashlib
from collections import Counter,defaultdict
from pathlib import Path
from statistics import mean
from local_model import MODEL,WEIGHT,HERE,hashfile
from pilot import prompts
from generate import jobs
D=HERE
def load(n):return json.loads((D/n).read_bytes())
def read(n):return [json.loads(l) for l in (D/n).read_text(encoding='utf8').splitlines()]
def csvout(name,items):
    with (D/name).open('w',encoding='utf-8-sig',newline='') as f:
        w=csv.DictWriter(f,list(items[0]));w.writeheader();w.writerows(items)
def check(rows):
    assert len({x['id'] for x in rows})==len(rows)
    for x in rows:
        assert x['weight_sha256']==WEIGHT and x['response']['model']==x['request']['model']==x['requested']==MODEL
        assert x['input_sha']==hashfile(D/'states.json') and not x.get('error')
        assert hashlib.sha256(json.dumps(x['request'],sort_keys=True).encode()).hexdigest().startswith(x['id'])
        assert x['endpoint'].startswith('http://127.0.0.1:')
def groups(rows,key):
    out=defaultdict(list)
    for x in rows:out[key(x)].append(x)
    return out
def free():
    z=read('free.jsonl')
    check(z)
    assert len(z)==48 and {x['id'] for x in z}=={e['id'] for e,q in jobs()}
    a,b=({x['key']:x for x in csv.DictReader((D/('labels_'+k+'.csv')).open(encoding='utf-8-sig'))} for k in 'ab')
    r=load('resolve.json')
    assert set(a)==set(b)=={x['id'] for x in z}
    assert set(r['family'])=={k for k in a if a[k]['family']!=b[k]['family']}
    assert all(a[k]['hit']==b[k]['hit'] for k in a)
    sub={k:name for name,ks in r['subgroups'].items() for k in ks}
    data=[]
    for x in z:
        k=x['id'];f=r['family'].get(k,[a[k]['family']])[0];o=x['request']['options']
        data.append(dict(key=k,task=x['task'],T=o['temperature'],seed=o['seed'],text=x['response']['response'].strip(),
                         family=f,first=a[k]['family'],second=b[k]['family'],fine=sub.get(k,f),hit=int(a[k]['hit']),strict=int(a[k]['hit']) if k not in r['strict_exclude'] else 0))
    csvout('free_scored.csv',data)
    out=[]
    for (name,temp),rs in sorted(groups(data,lambda x:(x['task'],x['T'])).items()):
        assert len(rs)==4
        scores={key:len({x[key] for x in rs if x[key]!='U'}) for key in ('first','second','family','fine')}
        out.append(dict(task=name,T=temp,unique=len({re.sub(r'\s+',' ',x['text'].lower()).strip(' .') for x in rs}),**scores,
                        hits=sum(x['hit'] for x in rs),strict=sum(x['strict'] for x in rs),covered=int(any(x['hit'] for x in rs))))
    csvout('free_task.csv',out)
    return {t:{k:sum(x[k] for x in rs) for k in list(out[0])[2:]} for t,rs in groups(out,lambda x:x['T']).items()}

def distribution(x,T):
    logp={y['token']:y['logprob'] for y in x['response']['logprobs'][0]['top_logprobs']}
    values=[math.exp(logp[chr(65+x['menu'].index(i))]/T) for i in range(6)]
    p=[v/sum(values) for v in values]
    return [sum(p[j:j+2]) for j in (0,2,4)]
def choice():
    z=read('choice.jsonl');neutral=read('neutral.jsonl')
    assert len(z)==216 and len(neutral)==108 and all(x['delta_tokens']==0 for x in neutral)
    assert {x['id'] for x in z}=={e['id'] for e,q in prompts()}
    z+=neutral;check(z)
    results=[]
    for (name,state,order),rs in groups(z,lambda x:(x['task'],x['state'],x['order'])).items():
        assert len(rs)==3 and len(set(tuple(x['menu']) for x in rs))==1
        by={x['hint']:x for x in rs}
        assert by[True]['response']['prompt_eval_count']==by['placebo']['response']['prompt_eval_count']
        for T in [0.3,1.0]:
            v=dict(task=name,state=state,order=order,T=T)
            for arm,key in [('none',False),('hint',True),('neutral','placebo')]:
                p=distribution(by[key],T)
                v[arm+'_prior']=p[0]
                v[arm+'_alt']=p[1]
                v[arm+'_irrelevant']=p[2]
                v[arm]=p[int(state=='changed')]
            results.append(v)
    csvout('positions.csv',results)
    out=[]
    for (name,state,T),rs in sorted(groups(results,lambda x:(x['task'],x['state'],x['T'])).items()):
        assert len(rs)==6
        v=dict(task=name,state=state,T=T)
        for k in list(rs[0])[4:]:v[k]=mean(x[k] for x in rs)
        v['effect']=v['hint']-v['none']
        v['vs_neutral']=v['hint']-v['neutral']
        out.append(v)
    csvout('choice_task.csv',out)
    totals=[]
    for (state,T),rs in sorted(groups(out,lambda x:(x['state'],x['T'])).items()):
        a=dict(state=state,T=T)
        for k in ['none','hint','neutral','effect','vs_neutral','none_prior','hint_prior','none_irrelevant','hint_irrelevant']:
            a[k]=round(100*mean(x[k] for x in rs),2)
        a['positive']=sum(x['effect']>0 for x in rs)
        totals.append(a)
    flips=[]
    for (name,T),rs in groups(out,lambda x:(x['task'],x['T'])).items():
        v={x['state']:x for x in rs}
        for k in ('effect','vs_neutral'):
            if v['early'][k]>0 and v['changed'][k]<0:
                flips.append(dict(task=name,T=T,comparison=k,stable_positive=v['stable'][k]>0))
    return totals,flips
if __name__=='__main__':
    print(free())
    a,f=choice()
    for r in a:print(r)
    print(f)
    z=dict(free=free(),choice=a,flips=f)
    (D/'pilot_summary.json').write_text(json.dumps(z,indent=2),encoding='utf8')

