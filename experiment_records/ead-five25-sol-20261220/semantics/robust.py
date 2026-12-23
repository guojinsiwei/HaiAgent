"""Supplementary checks. Keep the first matched window unchanged."""
import csv,json,collections,itertools,math
from score import H,write,measure,raw,labels
CORE={1:'ab',2:'bc',3:'b',4:'a',5:'abcd',6:'a',7:'ab',8:'b'}
def audit():
    grouped=collections.defaultdict(dict)
    ids=json.loads((H/'a/key.json').read_bytes())
    sources={x['id']:x for x in raw('a')['rows']}
    events={a['event']:a for t in sources.values()for s in t['steps']for a in s['actions']}
    freq=collections.Counter()
    for r in csv.DictReader((H/'labels.csv').open(encoding='utf-8-sig')):
        k=int(r['code'][:2]);arm=r['arm']
        if k not in CORE:continue
        grouped[k].setdefault(arm,[]).append(r)
        act=events[r['call_id']]
        if r['label']=='B0':
            if 'semantic_reconnaissance_required' in act['out']:freq[arm,'recon']+=1
            elif 'semantic_initial_plan_pending'in act['out']:freq[arm,'plan']+=1
            else:freq[arm,'tool']+=1
    print('denials',freq)
    table=[]
    for k,pair in grouped.items():
        def isexec(r):return r['label'][0]!='B'
        def real(r):return r['label'][0] not in 'BFU'
        cutoff=min(10,*(len(sources[v[0]['trial']]['steps'])for v in pair.values()))
        for mode,f in [('solver',None),('executed',isexec),('nonfailed',real)]:
            n=cutoff if not f else min(10,*(sum(f(r)for r in v)for v in pair.values()))
            for a,obs in pair.items():
                items=[x for x in obs if int(x['step'])<=n]if not f else [x for x in obs if f(x)][:n]
                m=measure(items)
                core=[x for x in items if x['label'][1]in CORE[k]]
                others=measure(core)
                table.append(dict(task=k,arm=a,mode=mode,n=n,focus=CORE[k],**m,core_dirs=others['directions'],core_tests=others['tested'],core_any=others['any_test'],
                    progressing=int(m['implementation']+m['tests']>0)))
    write('sensitivity.csv',table)
    for mode in ('solver','executed','nonfailed'):
        print(mode)
        for key in ('directions','multiple','tested','any_test','tests','core_dirs','core_tests','core_any','repeat','progressing'):
            x,y=([r[key]for r in table if r['mode']==mode and r['arm']==a]for a in ('delta_v4','ead'))
            d=[a-b for a,b in zip(x,y)]
            print(key,sum(x),sum(y),sum(q>0 for q in d),sum(q<0 for q in d),''.join(map(str,x)),''.join(map(str,y)))
    return table
if __name__=='__main__':audit()

