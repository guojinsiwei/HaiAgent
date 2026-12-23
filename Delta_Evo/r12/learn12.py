"""Offline transfer of context-dependent exploration policies. No provider or network."""
from collections import Counter, defaultdict
from pathlib import Path
import os
os.environ['OPENBLAS_NUM_THREADS']='1'
os.environ['OMP_NUM_THREADS']='1'
import numpy as np
from extract import read,check,digest,sha,HERE,INVENTORY
import json

def save(path,obj):
    # Bind exactly the same byte representation on both Windows and Linux.
    tmp=path.with_suffix('.partial')
    tmp.write_bytes((json.dumps(obj,sort_keys=True,indent=2,allow_nan=False)+'\n').encode())
    tmp.replace(path)

PHASES=('opening','route')
ARMS=('contrast','deepen')
DOMAINS=('appworld','swegym')
SEED=121217
MIN_SIM=0.68
K={'opening':8,'route':12}

def verified(root):
    data=read(root/'contexts.json')
    meta=read(root/'intake.json')
    check(digest(data)==meta['digest'] and data['inventory']==meta['inventory']==INVENTORY,'intake lock')
    check(all(sha(root/k)==v for k,v in data['source'].items()),'extractor drift')
    rows=data['rows']
    check(len(rows)==len(set(r['trajectory'] for r in rows))==513 and
          len(set(r['task'] for r in rows))==173 and len(set(r['group'] for r in rows))==33,'cohort')
    check(all(r['domain'] in DOMAINS and r['score'] in (0,1) for r in rows),'training row')
    return data

def compare(rows):
    """An arm is its assignment. No conditioning on compliance, future progress or score."""
    groups=defaultdict(dict)
    for r in rows:
        if not r['fork']:continue
        f=r['fork']
        p,=[p for p in r['points'] if p['kind']=='fork']
        check(f['action']==p['action'] and f['line']==p['at'] and p['window'] and p['route'],'fork anchor')
        common={k:r[k] for k in ('task','group','domain')}
        common.update(x=p['x'],phase=p['phase'],version=f['version'])
        g=groups[f['key']]
        if not g:g.update(common,key=f['key'],scores={})
        check(all(g[k]==v for k,v in common.items()),'prefix features diverged')
        a=f['action']
        check(a in ('native',*ARMS) and a not in g['scores'],'duplicate or unknown arm')
        g['scores'][a]=r['score']
    return list(groups.values())

def deltas(groups):
    for g in groups:
        s=g['scores']
        if 'native' not in s:continue
        for a in ARMS:
            if a in s:yield g,a,s[a]-s['native']

def features(bits):
    return (np.asarray([list(b) for b in bits],dtype=np.float64))

def units(x):
    norm=np.linalg.norm(x,axis=1,keepdims=True)
    return x/np.maximum(norm,1e-12)

def examples(rows):
    # Collapse identical observations per task. Each task has equal total mass
    # within a domain, regardless of trajectory length or branch count.
    bags=defaultdict(set)
    for r in rows:
        for p in r['points']:
            if p['route'] and p['window']:
                bags[(p['phase'],r['domain'],r['task'])].add(p['x'])
    mass=Counter((phase,d) for phase,d,_ in bags)
    byphase={phase:defaultdict(float) for phase in PHASES}
    for (phase,d,task),bits in sorted(bags.items()):
        weight=1/(mass[phase,d]*len(bits))
        for b in sorted(bits):byphase[phase][b]+=weight
    result={}
    for phase,counts in byphase.items():
        if not counts:continue
        bits=sorted(counts)
        freq=np.array([counts[b] for b in bits])
        result[phase]=(bits,features(bits),freq/freq.sum())
    return result

def metric(names,samples,groups,correct):
    # Inverse frequency is capped. A constant (including missing memory) carries
    # no similarity. Balance phases so long executions cannot swamp the opening.
    avg=np.mean([p@x for _,x,p in samples.values()],axis=0)
    base=np.where((avg>1e-5)&(avg<1-1e-5),np.clip(-np.log(avg+.04),.25,2.5),0)
    base=np.where(np.array(names)=='memory',0,base)
    # Signed differences between alternative and native at the same checkpoint.
    # Increase distances on predicates separating opposite preferences; reduce
    # those separating equal preferences. Ties contribute to the local prior,
    # never force an ordering. One vote per task and action. Bounded adjustment.
    gradient=np.zeros(len(names))
    if correct:
        for phase in PHASES:
            for arm in ARMS:
                decisive=[(g,d) for g,a,d in deltas(groups) if d and a==arm and g['phase']==phase]
                for i,(g,y) in enumerate(decisive):
                    for h,z in decisive[:i]:
                        if g['task']==h['task']:continue
                        gap=features([g['x'],h['x']])
                        gradient-=y*z*np.abs(gap[0]-gap[1])
    return base*np.exp(.45*np.tanh(gradient/3))

def cluster(x,p,n,seed):
    rng=np.random.default_rng(seed)
    centers=[x[rng.choice(len(p),p=p)]]
    for _ in range(min(n,len(p))-1):
        loss=p*np.maximum(0,1-(x@np.stack(centers).T).max(1))
        if loss.sum()<1e-10:break
        centers.append(x[rng.choice(len(p),p=loss/loss.sum())])
    c=np.stack(centers)
    for _ in range(40):
        labels=(x@c.T).argmax(axis=1)
        reps=np.zeros_like(c)
        np.add.at(reps,labels,x*p[:,None])
        new=units(reps[np.linalg.norm(reps,axis=1)>1e-10])
        if c.shape==new.shape and np.allclose(c,new,atol=1e-7):break
        c=new
    return c

def aliases(samples,names,w):
    reps=[];lookup={}
    for phase,(bits,x,p) in samples.items():
        z=units(x*np.sqrt(w))
        centers=cluster(z,p,K[phase],SEED+PHASES.index(phase))
        sims=z@centers.T
        best=sims.argmax(1)
        for i,center in enumerate(centers):
            idx=np.flatnonzero(best==i)
            if not len(idx):continue
            order=idx[sims[idx,i].argsort()]
            below=np.cumsum(p[order])/p[order].sum()
            cutoff=max(MIN_SIM,float(sims[order[np.searchsorted(below,.15)],i])-.000001)
            values=center/np.sqrt(np.where(w>0,w,1))
            c=dict(id=f'{phase[0]}{i:02d}',phase=phase,min_similarity=round(cutoff,8),
                   center={k:round(float(v),10) for k,v in zip(names,values) if v>1e-10},steps=[])
            reps.append(c)
            for j in idx:
                if sims[j,i]>=c['min_similarity']:lookup[phase,bits[j]]=c['id']
    return reps,lookup


def propose(rows,groups,reps,lookup,names):
    # Fork evidence is used as assigned. For ordinary reviews estimate only
    # the within-task association of pivot/stay with the final binary grade.
    # This weak signal can suggest a candidate, but never validate it.
    pool=defaultdict(dict)
    reviews=defaultdict(lambda:defaultdict(lambda:defaultdict(list)))
    trials=defaultdict(lambda:defaultdict(list))
    for r in rows:
        for p in r['points']:
            if not (p['route'] and p['window']):continue
            label=lookup.get((p['phase'],p['x']))
            if not label:continue
            pool[label][r['task']]=r['domain']
            if p['kind']=='review' and p['action'] in ('pivot','stay'):
                reviews[label][r['task']][p['action']].append((r['trajectory'],r['score']))
    for g,a,d in deltas(groups):
        label=lookup.get((g['phase'],g['x']))
        if label:trials[label][a].append(d)
    audit={}
    def rate(v):
        votes=dict(v)
        return sum(votes.values())/len(votes)
    for c in reps:
        k=c['id']
        support=Counter(pool[k].values())
        gap=[rate(s['pivot'])-rate(s['stay']) for s in reviews[k].values() if len(s)==2]
        weak=sum(gap)/(len(gap)+5)
        paired={a:tally(trials[k][a]) for a in ARMS}
        gain={a:sum(t)/(len(t)+5) for a,t in trials[k].items()}
        action='native';why='abstain'
        eligible=len(pool[k])>=4 and min(support.values(),default=0)>=2
        if eligible:
            direct=[a for a in ARMS if gain[a]>0]
            if direct:
                action=max(direct,key=gain.get)
                why='positive_assignment_balance'
            elif c['phase']=='route' and abs(weak)>1e-8:
                a='contrast' if weak>0 else 'deepen'
                if gain[a]>=0:
                    action=a
                    why='exploratory_review_only'
        # Choose the diagnostic and length from prevailing context. Never
        # force a switch, skip final verification, or edit the task directly.
        if action!='native':
            z=c['center']
            uncertain=z.get('hypothesis_uncertain',0)+z.get('hypothesis_boundary',0)
            prep='challenge' if uncertain>=z.get('expect_exhaust',0) else 'decompose'
            core=['deepen'] if action=='deepen' else ['propose','compare','choose']
            brief=c['phase']=='opening' or z.get('observed_failed',0)>.12
            c['steps']=[prep]+core+['execute_2' if brief else 'execute_4','reassess']
        audit[k]=dict(phase=c['phase'],support=support,paired=paired,review_tasks=len(gap),
                      review_nonzero=sum(abs(v)>1e-8 for v in gap),association=round(weak,6),
                      reason=why,action=action,steps=c['steps'])
    return audit

def tally(values):
    return {'win':sum(v>0 for v in values),'loss':sum(v<0 for v in values),'tie':sum(v==0 for v in values)}

def fit(rows,names,correct=True):
    g=compare(rows)
    samples=examples(rows)
    w=metric(names,samples,g,correct)
    reps,lookup=aliases(samples,names,w)
    audit=propose(rows,g,reps,lookup,names)
    model=dict(weights=dict(zip(names,w.round(10).tolist())),min_similarity=MIN_SIM,clusters=reps)
    return model,audit

def lookup_actions(model,phase,bits,names):
    if not bits:return []
    # The model JSON is key-sorted, the feature bitstrings follow the shared
    # dictionary in features.mjs. Never infer one order from the other.
    check(set(names)==set(model['weights']) and len(names)==len(model['weights']),'feature dictionary')
    w=np.sqrt([model['weights'][n] for n in names])
    cs=[c for c in model['clusters'] if c['phase']==phase]
    if not cs:return ['native']*len(bits)
    centers=units(features([[c['center'].get(n,0) for n in names] for c in cs])*w)
    sims=units(features(bits)*w)@centers.T
    result=[]
    for row,j in zip(sims,sims.argmax(1)):
        steps=cs[j]['steps']
        if not steps or row[j]<cs[j]['min_similarity']:result.append('native')
        else:result.append('deepen' if 'deepen' in steps else 'contrast')
    return result

def predict(model,groups,names):
    out={}
    for phase in PHASES:
        batch=[g for g in groups if g['phase']==phase]
        actions=lookup_actions(model,phase,[g['x'] for g in batch],names)
        out.update({g['key']:a for g,a in zip(batch,actions)})
    return out


def summarize(groups):
    g=[t for t in groups if len(t['scores'])>=2]
    return dict(keys=len(groups),comparable=len(g),single=len(groups)-len(g),
        with_native=sum('native' in t['scores'] for t in g),
        discordant=sum(len(set(t['scores'].values()))>1 for t in g),
        pairs={d:{a:tally([v for r,m,v in deltas(g) if m==a and r['domain']==d]) for a in ARMS}
               for d in DOMAINS})

def train(root,out):
    os.umask(0o077)
    data=verified(root)
    rows=data['rows'];names=data['features']
    groups=compare(rows)
    stats=summarize(groups)
    print('Verified',stats,flush=True)
    semantic,_=fit(rows,names,False)
    model,audit=fit(rows,names)
    test=evaluate(rows,names,groups)
    before=predict(semantic,groups,names);after=predict(model,groups,names)
    changes={k:round(model['weights'][k]/v,6) for k,v in semantic['weights'].items()
             if v and abs(model['weights'][k]-v)>1e-8}
    report=dict(dataset=digest(data),inventory=INVENTORY,training_code=sha(Path(__file__)),
        version='r12.0',seed=SEED,objective='official_binary_success_only',training_count=len(rows),
        domains=Counter(r['domain'] for r in rows),scores=Counter(str(r['score']) for r in rows),
        model=digest(model),numpy=np.__version__,evidence=stats,clusters=audit,
        weights_ratio=changes,training_action_changes=sum(before[k]!=after[k] for k in before),
        held_out=test,training_family_match=replay(groups,after),
        status='candidate_only',new_workflow_evaluations=0,paid_requests=0,
        reason='No prospective paired outcomes for this new program. Historical assignments test action families only.')
    out.mkdir(exist_ok=True,parents=True)
    save(out/'model.json',model)
    save(out/'semantic.json',semantic)
    save(out/'report.json',report)
    print('Actions',Counter(v['action'] for v in audit.values()),'weight changes',changes)
    print('Held-out',test,flush=True)
    print('Model',sha(out/'model.json'))

def replay(groups,actions):
    # Assignment-level support for the *family* only, not an evaluation of
    # the new workflow. Unsupported choices have no counterfactual label.
    valid=[g for g in groups if len(g['scores'])>=2 and 'native' in g['scores']]
    chosen=[g for g in valid if actions[g['key']]!='native']
    aligned=[g for g in chosen if actions[g['key']] in g['scores']]
    return dict(native_comparable=len(valid),recommendations=len(chosen),
                unsupported=len(chosen)-len(aligned),aligned=len(aligned),
                **tally([g['scores'][actions[g['key']]]-g['scores']['native'] for g in aligned]))

def evaluate(rows,names,groups):
    out={}
    for unit in ('domain','group'):
        before={};after={}
        for key in sorted({g[unit] for g in groups}):
            train=[r for r in rows if r[unit]!=key]
            holdout=[g for g in groups if g[unit]==key]
            check(not ({r['task'] for r in train}&{g['task'] for g in holdout}),'fold overlap')
            for target,correct in ((before,False),(after,True)):
                model,_=fit(train,names,correct)
                target.update(predict(model,holdout,names))
        out[unit]={}
        for d in DOMAINS:
            subset=[g for g in groups if g['domain']==d]
            out[unit][d]=dict(semantic=replay(subset,before),feedback=replay(subset,after),
                               changed=sum(before[g['key']]!=after[g['key']] for g in subset))
    return out

if __name__=='__main__':
    import argparse
    cli=argparse.ArgumentParser(description=__doc__)
    cli.add_argument('--out',type=Path,default=HERE/'artifacts')
    train(HERE,cli.parse_args().out)
