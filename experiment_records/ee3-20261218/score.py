"""Pair the blinded labels with clean historical trials. No calls, no command replay."""
from review import *
import math,random
from collections import Counter,defaultdict
def tab(f,rows):
    with (ROOT/f).open('w',encoding='utf-8-sig',newline='') as h:
        w=csv.DictWriter(h,fieldnames=list(rows[0]));w.writeheader();w.writerows(rows)
def tsv(f):
    return dict((k,v) for k,*v in (l.split('\t') for l in (ROOT/f).read_text(encoding='utf-8-sig').splitlines() if l.strip()))
same=tsv('same.tsv')
ext=tsv('extend.tsv')
adj=tsv('adjudication.tsv')
late=tsv('late.tsv')
BENCH={'tb2':'TB2.0','TB2.0':'TB2.0','sweverified':'SWE-Verified','swepro':'SWE-Pro','appworld':'AppWorld','longcli':'LongCLI','tb21':'TB2.1'}
def meta():
    m={}
    def reg(a,limit,ep,ver):
        key=(a['pair'],a['method']);assert key not in m
        m[key]=dict(cny=limit,endpoint=ep,revision=ver)
    for a in map(json.loads,(ROOT/'tb/pairs.jsonl').read_bytes().splitlines()):
        reg(a,a['config']['limits']['estimatePeakCny'],a['config']['endpoint'],a['version'].split()[-1])
    for a in read(ROOT/'swe/manifest.json'): reg(a,a['config']['per_run_cny'],a['config']['endpoint'],a['version'][:12])
    for a in read(ROOT/'other/manifest.json'): reg(a,a['cny'],a['endpoint'],a['source_hash'][:12])
    for a in read(ROOT/'tb/pilot_limits.json'):
        a.update(pair='pilot62/'+a['task']);reg(a,a['measured']['estimatePeakCny'],a['protocol']['endpoint'],a['version'].split()[-1])
    return m
def build():
    tbl=meta();seen=set();rows=[];bucket=defaultdict(dict)
    for tag in ('pilot','tb','swe','other'):
        mm=read(ROOT/(tag+'.key.json'));ll=lab(tag);dd=lab(tag,'diag')
        assert set(ll)<=set(mm)
        for k,v in mm.items():
            assert k not in seen and (k in ll or not v['hits']),k
            seen.add(k)
            trace=read(ROOT/'blind'/tag/(k+'.json'));a=trace['steps'];assert len(a)==v['n']
            default=['0']*3+['文本筛查未见合格信号'] if a else ['-1']*3+['无可用环境动作']
            first=ext.get(k,ll.get(k,default))
            b,p,r,reason=adj.get(k,first)
            b,p,r=map(int,(b,p,r));status='B' if b>0 else ('N' if b==0 else 'U')
            assert b>0 or b==p==r
            action={x['n']:i for i,x in enumerate((s for s in a if not rejected(s)),1)}
            seen_b=b in v['hits'] if b>0 else ''
            dp=dr=d=win=decision=tp=tr=''
            diag_note=''
            if b>0:
                if r:assert p and r>=p
                assert b in action
                win=min(12,len(action)-action[b])
                bn=a[b-1]['turn']
                decision=len({x['turn'] for x in a[b:] if x['n'] in action and action[x['n']]<=action[b]+12 and x['turn']>bn})
                dp=action[p]-action[b] if p else 0
                dr=action[r]-action[b] if r else 0
                if p:
                    assert 0<dp<=12 and a[p-1]['turn']>bn,k
                    tp=a[p-1]['turn']-bn
                if r:
                    assert dp<=dr<=12 and a[r-1]['turn']>bn,k
                    tr=a[r-1]['turn']-bn
                if tag!='other':
                    if p:d=1
                    elif tag=='pilot':d=0
                    else:
                        d,diag_note=dd[k];d=int(d)
            e24=late_note=late_p=''
            if tag!='other' and b>0:
                e24=int(p>0)
                if not p:
                    late_p,late_note=late[k];late_p=int(late_p)
                    if late_p:
                        assert 12<action[late_p]-action[b]<=24 and a[late_p-1]['turn']>bn
                        e24=1
            rec=dict(group=tag,id=k,pair=v['pair'],benchmark=BENCH[v['benchmark']],task=v['task'],model=v['model'],method=v['method'],
                     **tbl[(v['pair'],v['method'])],recorded=len(a),actions=len(action),refusals=len(a)-len(action),signals=len(v['hits']),anchor_signal=seen_b,
                     status=status,b=b,p=p,r=r,window=win,decisions=decision,delay_p=dp,delay_r=dr,turns_p=tp,turns_r=tr,EE2=d,
                     EE6=int(0<dp<=6) if b>0 else '',EE3=int(p>0) if b>0 else '',RR6=int(0<dr<=6) if b>0 else '',RR=int(r>0) if b>0 else '',
                     official=int(v['score']),reason=reason,diagnosis=diag_note,source=v['source'],EE24=e24,firstEE=int(int(first[1])>0) if b>0 else '',late_p=late_p,late_note=late_note)
            assert v['score'] in [0,1] and rec['method'] not in bucket[v['pair']]
            rows.append(rec);bucket[v['pair']][v['method']]=rec
    tab('trials.csv',rows)
    pairs=[];seen_same=set()
    for key,g in bucket.items():
        x=g['delta']
        for method,y in g.items():
            if method=='delta':continue
            for a in ('benchmark','task','model','cny','endpoint'):assert x[a]==y[a]
            both=x['b']>0 and y['b']>0
            idx=min(x['id'],y['id'])
            zz=dict(pair=key,benchmark=x['benchmark'],model=x['model'],cny=x['cny'],task=x['task'],baseline=method,group=x['group'],
                    jointly_blocked=int(both),similar_obstacle=same.get(idx,[''])[0] if both else '')
            if zz['similar_obstacle']:seen_same.add(idx)
            for m,t in zip(('D','B'),(x,y)):
                for a in ('id','status','b','p','r','delay_p','delay_r','decisions','window','EE2','EE6','EE3','RR6','RR','official','reason','EE24','firstEE'):zz[m+'_'+a]=t[a]
            pairs.append(zz)
    assert set(same)==seen_same,set(same)-seen_same
    tab('pairs.csv',pairs)
    return rows,pairs
def sign(w,l):
    n=w+l
    return min(1.,2*sum(math.comb(n,i) for i in range(min(w,l)+1))/2**n)
def per_task(pair):return pair['benchmark'],pair['task']
def cmp(a,metric,boot=False):
    z=[(x['D_'+metric],x['B_'+metric],per_task(x)) for x in a if x['D_'+metric]!='' and x['B_'+metric]!='']
    n=len(z)
    if not n:return dict(n=0)
    d=sum(x for x,y,t in z);r=sum(y for x,y,t in z)
    w=sum(x>y for x,y,t in z);l=sum(x<y for x,y,t in z)
    g=defaultdict(list)
    for x,y,t in z:g[t].append(x-y)
    result=dict(n=n,tasks=len(g),delta=d,baseline=r,diff_pp=round(100*(d-r)/n,3),win=w,tie=n-w-l,loss=l,sign_p=round(sign(w,l),6),equal_task_diff_pp=round(100*sum(sum(o)/len(o) for o in g.values())/len(g),3))
    if boot:
        rng=random.Random(20261218);groups=[(sum(o),len(o)) for o in g.values()]
        b=[]
        for i in range(10000):
            sample=rng.choices(groups,k=len(groups))
            b.append(100*sum(s for s,k in sample)/sum(k for s,k in sample))
        b.sort();result['cluster95']=[round(b[249],2),round(b[9749],2)]
    return result
def summarize(q,boot=False):
    out=dict(pairs=len(q),tasks=len(set(map(per_task,q))))
    for m in ('D','B'):
        out[m]=dict(Counter(t[m+'_status'] for t in q))
        for key in ['EE2','EE3','RR','official']:out[m][key]=sum(t[m+'_'+key] or 0 for t in q)
    for key in ['EE2','EE6','EE3','RR6','RR','official','EE24','firstEE']:out[key]=cmp(q,key,boot)
    matched=[t for t in q if t['jointly_blocked']]
    out['blocked_official']=cmp(matched,'official')
    for m in ('D','B'):
        out[m+'_flow']={label:[len(a),sum(t[m+'_official'] for t in a)] for label,k in [('no_progress',0),('progress_only',1),('resolved',2)] for a in [[v for v in matched if v[m+'_EE3']+v[m+'_RR']==k]]}
    return out
def report(rows,pairs):
    ex=[x for x in pairs if x['baseline']=='recuris']
    match=[x for x in ex if x['jointly_blocked']]
    assert len(ex)==190
    contrib=set(map(per_task,[x for x in ex if x['group']=='pilot']))
    summary={}
    for key,part in [('external',ex),('added',[x for x in ex if x['group']!='pilot']),('tasks_outside_pilot',[x for x in ex if per_task(x) not in contrib]),
                     ('same_condition',[x for x in match if x['similar_obstacle']]),('both_decision',[x for x in match if min(x['D_decisions'],x['B_decisions'])>0]),
                     ('both_full_window',[x for x in match if min(x['D_window'],x['B_window'])==12]),
                     ('gpt_only',[x for x in ex if x['model'].startswith('gpt')]),
                     ('excluding_swe_ds',[x for x in ex if not (x['group']=='swe' and x['model']=='deepseek-flash')])]:
        summary[key]=summarize(part,key in ('external','same_condition','added','tasks_outside_pilot','gpt_only'))
    for scope,qq,fields in [('external_bench',ex,['benchmark']),('external_model',ex,['benchmark','model']),('external_limits',ex,['benchmark','model','cny']),('internal',[x for x in pairs if x['group']=='other'],['baseline']),('internal_bench',[x for x in pairs if x['group']=='other'],['baseline','benchmark'])]:
        g=defaultdict(list)
        for x in qq:g['/'.join([scope]+[str(x[f]) for f in fields])].append(x)
        for k,q in sorted(g.items()):summary[k]=summarize(q,scope=='external_bench')
    tab('summary.csv',[dict(stratum=k,pairs=s['pairs'],tasks=s['tasks'],D_blocked=s['D'].get('B',0),B_blocked=s['B'].get('B',0),D_unknown=s['D'].get('U',0),B_unknown=s['B'].get('U',0),D_progress_all=s['D']['EE3'],B_progress_all=s['B']['EE3'],**{key+'_'+field:s[key].get(field,'') for key in ('EE2','EE6','EE3','EE24','RR6','RR','official','firstEE') for field in ['n','tasks','delta','baseline','diff_pp','win','tie','loss','sign_p']}) for k,s in summary.items()])
    tab('curves.csv',[dict(set=qname,n=len(q),step=k,**{m+key:sum(0<t[m+'_delay_'+key]<=k for t in q) for m in ('D','B') for key in ['p','r']}) for qname,q in [('external',match),('condition',[x for x in match if x['similar_obstacle']]),('TB2.0',[x for x in match if x['group']!='swe']),('SWE-Verified',[x for x in match if x['group']=='swe'])] for k in range(1,13)])
    dump(ROOT/'results.json',summary)
    for k,x in summary.items():
        if 'limits/' in k or 'internal_bench/' in k:continue
        print(k,x['pairs'],x['tasks'],*['%d/%d/%d'%(x[z].get('delta',0),x[z].get('baseline',0),x[z]['n']) for z in ['EE2','EE6','EE3','RR','official']])
    print('external',summary['external'])
    print('reference',len(rows),sum(x['actions'] for x in rows),sum(x['actions'] for x in rows if x['group']!='other'))
if __name__=='__main__':report(*build())

