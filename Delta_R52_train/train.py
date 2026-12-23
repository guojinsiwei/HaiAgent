"""Interleaved, fixed-worker training and disjoint frozen validation. No repeated paid jobs."""
from concurrent.futures import ThreadPoolExecutor,as_completed
from collections import Counter
import fcntl,sys
from engine import ROOT,WORKER,SOURCE,NATIVE,setup,gate,save,read,read_manifest,check,digest,attempt,make,prepare_files
from learner import learn,choose
import os,time,tempfile,hashlib,re
from pathlib import Path
DOMAINS=('appworld','swegym')
TARGET=dict(appworld=59,swegym=99)
def inputs():
    hashes={}
    for pat in ['*.py','*.mjs','delta2_evo/**/*.py','delta2_evo/**/*.mjs','delta2_evo/profiles/tb2-gpt.json',
                'delta2_evo/deployment/route.yml','delta2_evo/deployment/prep.gitconfig','frozen_delta/*.mjs',
                'all.json','app_ready.json','gym_plan.json','pilot-exclusions.json']:
        for f in ROOT.glob(pat):
            hashes[str(f.relative_to(ROOT))]=hashlib.sha256(f.read_bytes()).hexdigest()
    return dict(version='R52-first-commitment-2',worker=WORKER,source=SOURCE,model=gate.MODEL,
                peer=gate.PEER,endpoint=gate.ENDPOINT,workers=4,first_wave=1,train=TARGET,validation_per_domain=15,hashes=hashes)
def pool():
    apps=read('app_ready.json')
    gym=read('gym_plan.json')
    allrows={r['id']:r for r in read_manifest(ROOT/'all.json')['tasks']}
    ordered=apps['train']+apps['validation']+gym['tasks']+gym['reserves']
    check(len(apps['train'])==60 and len(apps['validation'])==15,'app plan')
    check(len({r['id'] for r in ordered})==len(ordered),'duplicate')
    groups={'train':set(),'validation':set()}
    for row in ordered:
        check(all(row[k]==v for k,v in allrows[row['id']].items()),'manifest')
        groups[row['split']].add(row['group'])
    check(not groups['train']&groups['validation'],'split leakage')
    pilot=read('pilot-exclusions.json')['rows']
    check(sorted(r['benchmark'] for r in pilot)==list(DOMAINS) and
          all(r['split']=='train' for r in pilot),'pilot exclusion')
    return [r for r in ordered if r['id'] not in {x['id'] for x in pilot}]
def available(ordered):
    gy=read('gym_ready.json')
    byid={r['id']:r for r in gy}
    check(len(gy)==len(byid) and not set(byid)-{r['id'] for r in ordered if r['benchmark']=='swegym'}-
          {r['id'] for r in read('pilot-exclusions.json')['rows']},'gym ids')
    out=[]
    for row in ordered:
        if row['benchmark']=='appworld':out.append(row)
        elif row['id'] in byid:
            ready=byid[row['id']]
            check(all(ready[k]==v for k,v in row.items()) and re.fullmatch('sha256:[0-9a-f]{64}',ready['image_id']),'gym metadata')
            out.append(ready)
    return out
def locked(path,data):
    if path.exists():check(read(path)==data,'drift '+str(path))
    else:save(path,data)
    return read(path)

def checkpoint(path,previous,history):
    chosen,counts=learn(previous,history)
    return locked(path,dict(parent=previous,policy=chosen,policyId=digest(chosen),decisions=counts,
                            history=digest(history),paired=sum(x['status']=='matched' for x in history)))['policy']
def run():
    setup()
    ordered=pool()
    first=inputs()
    prior=locked(ROOT/'campaign.json',first)
    save('ingress-start.json',gate.verify())
    tag=digest(prior)
    history={d:[] for d in DOMAINS}
    heldout={d:[] for d in DOMAINS}
    policy={d:dict(NATIVE) for d in DOMAINS}
    runs=ROOT/'runs'
    runs.mkdir(exist_ok=True)
    def report(status):
        data=dict(status=status,experiment=tag,time=time.time(),policy=policy)
        for name,groups in [('train',history),('validation',heldout)]:
            data[name]={}
            for d,h in groups.items():
                data[name][d]=dict(attempted=len(h),outcomes=dict(Counter(x['status'] for x in h)),
                   scored={a:sum(a in x for x in h) for a in ('parent','child')},
                   tokens=sum(x[a]['physical'] for x in h for a in ('parent','child') if a in x))
        save('progress.json',data)
    def blocked(d):
        h=history[d]
        return (len(h)>=2 and all(x['status']=='error' for x in h[-2:])) or (
            len(h)>=4 and all(x['status']!='matched' for x in h[-4:]))
    if prior.get('version')=='R52-first-commitment-2':
        from continuation import resume
        report('recovering')
        resume(tag,ordered,locked,history,policy)
        report('between_batches')
    with ThreadPoolExecutor(max_workers=4) as executor:
        i=0
        while True:
            if (ROOT/'HOLD').exists():return report('held')
            directory=runs/f'{i:04d}'
            path=directory/'batch.json'
            if path.exists(): batch=read(path)
            else:
                check(first==inputs(),'frozen training files changed')
                ready=available(ordered)
                done={x['task'] for group in (history,heldout) for h in group.values() for x in h}
                train_done=all(len(history[d])==TARGET[d] for d in DOMAINS)
                phase='validation' if train_done else 'train'
                if train_done:
                    locked(ROOT/'frozen.json',dict(policy=policy,experiment=tag,history=digest(history)))
                candidates={}
                for d in DOMAINS:
                    if phase=='validation' and policy[d]==NATIVE:continue
                    if blocked(d):continue
                    if phase=='validation' and len(heldout[d])>=2 and all(x['status']=='error' for x in heldout[d][-2:]):continue
                    capacity=15-len(heldout[d]) if train_done else TARGET[d]-len(history[d])
                    lim=1 if not history[d] else 4
                    candidates[d]=[row for row in ready if row['split']==phase and row['benchmark']==d and row['id'] not in done][:min(lim,capacity)]
                selected=[candidates[d][j] for j in range(4) for d in candidates if len(candidates[d])>j][:4]
                if not selected:
                    if train_done and all(policy[d]==NATIVE or len(heldout[d])==15 for d in DOMAINS):
                        return report('complete')
                    prep=read('gym_prepare.json')
                    if (prep['status']=='preparing' and time.time()-prep['time']<300 and 'swegym' in candidates and
                        (len(history['swegym'])<TARGET['swegym'] if not train_done else len(heldout['swegym'])<15)):
                        report('waiting_for_images');time.sleep(30);continue
                    return report('needs_inspection')
                directory.mkdir(exist_ok=True)
                arms={d:dict(parent=NATIVE if train_done else policy[d],
                      child=policy[d] if train_done else choose(policy[d],history[d])) for d in DOMAINS}
                batch=locked(path,dict(index=i,experiment=tag,phase=phase,rows=selected,arms=arms))
            check(batch['experiment']==tag and batch['index']==i,'batch identity')
            phase=batch['phase']
            exp=digest(batch)
            results={}
            pending={}
            report('running')
            for row in batch['rows']:
                d=row['benchmark']
                check(row['split']==phase and batch['arms'][d]['parent']==(policy[d] if phase=='train' else NATIVE),'batch policy')
                folder=directory/digest(row['id'])[:16]
                pending[executor.submit(attempt,row,exp,**batch['arms'][d],root=folder)]=row['id']
            for f in as_completed(pending):results[pending[f]]=f.result()
            for row in batch['rows']:
                x=results[row['id']]
                check(x['task']==row['id'] and x['experiment']==exp and x['split']==phase,'result')
                (history if phase=='train' else heldout)[row['benchmark']].append(x)
            if phase=='train':
                for d in DOMAINS:
                    policy[d]=checkpoint(directory/(d+'.json'),policy[d],history[d])
            locked(directory/'done.json',dict(phase=phase,policy=policy,results=digest(results)))
            print('ROUND',i,phase,policy,flush=True)
            i+=1
            report('between_batches')

def test():
    import copy
    ordered=pool()
    first=inputs()
    available(ordered)
    with tempfile.TemporaryDirectory(dir=ROOT) as tmp:
        tmp=Path(tmp)
        def match(i,sa,sb,ta,tb):
            return dict(task=str(i),group=str(i),domain='swegym',split='train',status='matched',state='rival',
                parent=dict(policy=NATIVE,score=sa,tokens=ta),child=dict(policy=choose(NATIVE,[]),score=sb,tokens=tb))
        rows=[match(i,0,1,5,9) for i in range(3)]
        check(learn(NATIVE,rows[:2])[0]==NATIVE,'small n')
        policy=checkpoint(tmp/'progress.json',NATIVE,rows)
        check(policy['rival']=='contrast' and policy['solo']=='native','promotion')
        row=ordered[0]
        job=make(row,'parent',digest(first),policy)
        prepare_files(job,tmp)
        check(read(tmp/'policy.json')==policy and choose(policy,rows)['rival']!=policy['rival'],'reload')
        check(learn(NATIVE,[match(i,1,0,100,1) for i in range(5)])[0]==NATIVE,'success priority')
        check(learn(NATIVE,[match(i,1,1,100,95) for i in range(4)])[0]==policy,'token win')
        check(learn(NATIVE,[match(i,1,1,100,99) for i in range(4)])[0]==NATIVE,'noise')
        check(learn(NATIVE,[{**x,'status':'error'} for x in rows])[0]==NATIVE,'fault')
        for bad in [[dict(rows[0],split='validation')],rows+rows]:
            try:learn(NATIVE,bad)
            except ValueError:pass
            else:raise ValueError('leak')
    print('OFFLINE_TRAIN_OK',digest(first),len(ordered))
if __name__=='__main__':
    os.umask(0o077)
    if sys.argv[1:] == ['check']:test()
    elif sys.argv[1:]==['start']:
        with open('train.lock','a') as lock:
            fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
            run()
    else:raise SystemExit('check or start')
