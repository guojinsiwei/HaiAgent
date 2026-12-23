"""Compare externally observed investigations; labels are frozen before joining run IDs."""
from prepare import *
import math,itertools,statistics,hashlib
import labels_code,labels_app,labels_tb,labels_long
mods=(labels_code,labels_app,labels_tb,labels_long)
labels={k:v.split() for m in mods for k,v in m.LABELS.items()}
routes={k:v for m in mods for k,v in m.ROUTES.items()}
notes={k:v for m in mods for k,v in m.NOTES.items()}
names={'O':'定向','B':'遭拦截','F':'失败无信息','P':'定向调查','D':'获得区分性结果','I':'实施','V':'常规验证或提交','R':'无信息重复','U':'无法判定'}
def write(name,rows):
    with (H/name).open('w',encoding='utf-8-sig',newline='')as f:
        w=csv.DictWriter(f,fieldnames=list(rows[0]));w.writeheader();w.writerows(rows)
def run(tag='a'):
    data=raw(tag);ids=json.loads((H/tag/'key.json').read_bytes())
    assert set(labels)==set(ids),(set(ids)-set(labels),set(labels)-set(ids))
    byid={r['id']:r for r in data['rows']}
    pairs=collections.defaultdict(dict);allrows=[];bycode={}
    for code in sorted(ids):
        row=byid[ids[code]];task=int(code[:2]);arm=row['arm'];steps=row['steps'];seen=set()
        sol=[r for r in row['calls']if r['role']=='solver']
        acts=[a for s in steps for a in s['actions']]
        assert len(acts)==len(labels[code]),(code,len(acts),len(labels[code]))
        assert len(steps)==len(sol)
        upto=0
        for s,q in zip(steps,sol):
            if [a['name']for a in s['actions']]!=[t for t in q['toolnames']if not t.startswith('kz_')]:
                assert s['i']==len(steps)
                break
            upto+=1
        obs=[]
        for a,label in zip(acts,labels[code]):
            k,c=label;n=a['id']
            assert k in names and (c in routes[task] or c=='0')and (c!='0'if k in 'PD'else c=='0'if k in 'OBFU'else True),(code,n,label)
            assert n==len(obs)+1
            s=steps[a['step']-1]
            desc=routes[task].get(c,'')
            new=k in 'PD'and c not in seen
            if k in 'PD':seen.add(c)
            note=notes.get(code,{}).get(n,'')
            if k=='D':assert note,(code,n)
            obs.append(dict(code=code,task=row['task'],arm=arm,step=a['step'],temp=s['temperature'],action=n,tool=a['name'],label=label,
                meaning=names[k],direction=desc,new_probe=int(new),basis=note,tool_result=a['status'],call_id=a['event'],
                arg_hash=a['key'],receipt_hash=a['receipt'],request_uid=s['uid'],trial=row['id']))
        pairs[task][arm]=(obs,upto,code,row['final'])
        bycode[code]=obs;allrows.extend(obs)
    write('labels.csv',allrows)
    main=[];short=[];full=[];alltable={}
    for task,d in pairs.items():
        if len(d)!=2:continue
        n=min(10,*(x[1] for x in d.values()))
        if n<10:assert all(x[1]>=10 or x[3]for x in d.values())
        matched=min(10,*(len(x[0])for x in d.values()))
        for a,(obs,upto,code,end)in d.items():
            for window,tt,items in [('same_steps',n,[r for r in obs if r['step']<=n]),('ten_steps',10,[r for r in obs if r['step']<=10]),
                                 ('same_actions',matched,obs[:matched]),('snapshot',upto,obs)]:
                metrics=measure(items)
                part=dict(task=task,arm=a,window=window,cut=tt,**metrics)
                alltable[task,a,window]=part;full.append(part)
    write('paired.csv',full)
    summaries={}
    for window in ('same_steps','ten_steps','same_actions','snapshot'):
        cohort=[k for k,d in pairs.items()if len(d)==2]
        stats={}
        for metric in list(full[0])[4:]:
            x=[alltable[k,'delta_v4',window][metric]for k in cohort]
            y=[alltable[k,'ead',window][metric]for k in cohort]
            diff=[a-b for a,b in zip(x,y)]
            plus=sum(i>0 for i in diff);minus=sum(i<0 for i in diff)
            p=min(1,2*sum(math.comb(plus+minus,i)for i in range(min(plus,minus)+1))/2**(plus+minus))
            stats[metric]=dict(delta=sum(x),ead=sum(y),wins=plus,draws=len(x)-plus-minus,losses=minus,paired_sign_p=p)
        summaries[window]=stats
    report=dict(snapshot=data['finish'],experiment=data['experiment'],tasks=len(cohort),traces=len(labels),
        counts=dict(collections.Counter(r['arm']for r in allrows)),source_sha=hashlib.sha256((H.parent/'receipts'/f'semantic-snapshot-{tag}.json').read_bytes()).hexdigest(),summary=summaries)
    (H/'summary.json').write_text(json.dumps(report,indent=2,ensure_ascii=False),encoding='utf-8')
    print(report['snapshot'],report['counts'])
    for w,x in summaries.items():print(w,', '.join(f'{k}={v["delta"]}/{v["ead"]}'for k,v in x.items()))
    for r in full:
        if r['window']=='same_steps':print(*r.values())
def measure(items):
    types=collections.Counter(r['label'][0]for r in items)
    def dirs(chars):return {r['label'][1]for r in items if r['label'][0]in chars and r['label'][1]!='0'}
    distinct={r['arg_hash']for r in items if r['label'][0]not in 'B'}
    different=len(dirs('PD'))
    return dict(actions=len(items),distinct=len(distinct),probes=types['P']+types['D'],directions=different,
        multiple=int(different>=2),tested=len(dirs('D')),any_test=int(bool(types['D'])),tests=types['D'],
        including_edits=len(dirs('PDI')),repeat=types['R'],denied=types['B'],empty_error=types['F'],
        orientation=types['O'],implementation=types['I'],verification=types['V'],unclear=types['U'])
if __name__=='__main__':run()

