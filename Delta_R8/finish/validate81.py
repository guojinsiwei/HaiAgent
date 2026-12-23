"""Rebuild both train-only policies, then run just the unique held-out arms."""
import fcntl,sys,os,time,traceback
from pathlib import Path
from collections import Counter
import budget81,engine,train,guard81,validation8,plan8,cycle8
from run81 import ROOT,PARENT,read,digest,save,check,freeze,key,route,batch,gate,Admission,signature,offline
from repairjobs81 import ownership
from combine81 import collect,verify_arm,opening,summary,fit_full

def state(phase,**extra):
    save('final-progress.json',dict(phase=phase,time=time.time(),**extra))

def refit8(waves):
    history=[]; model=plan8.INIT
    for i,rows in enumerate(waves,1):
        history.extend(rows)
        model=cycle8.update(history,model)
        model['evaluation']='retrospective_after_repair'
        freeze(f'completed-r8-g{i}.json',model)
    return model

def schedule(plan,guard,traditional):
    check(guard['fixed']==traditional['fixed'] and
          guard['audit']['paired']==traditional['audit']['paired']==24,'incomplete fit')
    common,alias=cycle8.validation(plan,guard)
    base,basealias=cycle8.validation(plan,traditional)
    jobs=[];assignment={}
    def rules(m,d):
        return sorted(digest(r) for r in m['rules'] if r['domain']==d)
    # Use the same Continue/fixed baselines for both learned policies.
    for n,t in enumerate(plan['validation']):
        d=plan['descriptors'][t]['row']['benchmark']
        by_slot={c['slot']:c for c in common if c['task']==t}
        slots={k:key(v) for k,v in by_slot.items()}
        others=[]
        if t in alias:slots['learned']=slots[alias[t]]
        if t in basealias:slots['r8']=slots[basealias[t]]
        elif rules(guard,d)==rules(traditional,d):slots['r8']=slots['learned']
        else:
            old,=[c for c in base if c['task']==t and c['slot']=='learned']
            slots['r8']=key(old)
            others.append(old)
        assignment[t]=slots
        chosen=list(by_slot.values())+others
        if n%2:chosen.reverse()
        jobs.extend(chosen)
    check(16<=len(jobs)<=32 and len(assignment)==8 and len({key(x) for x in jobs})==len(jobs),'validation duplicates')
    check(all(x['row']['split']=='validation' for x in jobs),'validation only')
    # Alternate domains, do not wait for all AppWorld tasks before starting SWE-Gym.
    left=[[c for c in jobs if c['domain']==d] for d in ('appworld','swegym')]
    jobs=[q[i] for i in range(max(map(len,left))) for q in left if i<len(q)]
    return jobs,assignment

def protocol():
    ownership()
    cfg=read('campaign.json')
    check(cfg['inputs']==digest(train.inputs()) and cfg['signature']==signature(),'source drift')
    here=Path(__file__).resolve().parent
    deps={p:budget81.sha(here/p) for p in ('validate81.py','combine81.py')}
    return dict(controller=deps,campaign=digest(cfg),selection='R8.1 vs Continue and train-selected fixed',
         validation=8,primary='official pass count',secondary=['total tokens','joint-success tokens'],
         parent=digest(read(PARENT/'campaign.json')))

def results(jobs,assignment,tag,version):
    rows=[]; billed=0
    by_key={key(c):c for c in jobs}
    for t,slots in assignment.items():
        c=by_key[slots['control']]
        row=dict(task=t,split='validation',group=c['row']['group'],domain=c['domain'],opening=opening(c))
        for side in ('control','fixed','learned'):
            k=slots[version if side=='learned' else side]
            same=next((s for s in ('control','fixed') if s in row and k==slots[s]),None)
            if same:
                row[side]=dict(row[same],physical=0,reused=same)
                continue
            spec=by_key[k]
            check(spec['task']==t and opening(spec)==row['opening'],'validation identity')
            folder=ROOT/'runs'/k
            if not (folder/'outcome.json').exists() or read(folder/'outcome.json')['status']!='scored':
                row[side]=dict(job=k,status='error');continue
            arm=verify_arm(folder,spec,tag)
            billed+=arm['physical']
            arm['linked_path']=guard81.path(dict(arm,action=arm['actual']))
            row[side]=arm
        rows.append(row)
    out=validation8.evaluate(rows)
    out['algorithm']=version
    out['physical_including_shared_controls']=billed
    out['linked_heldout_actions']=dict(Counter(r['learned'].get('linked_path') or 'none' for r in rows))
    out['independent_learned_rollouts']=sum(slots[version] not in (slots['control'],slots['fixed']) for slots in assignment.values())
    if not out['independent_learned_rollouts']:
        out['interpretation']='Identical policy. No independent improvement evidence.'
    name='guard' if version=='learned' else 'r8'
    save(name+'-validation-pairs.json',rows)
    save(name+'-results.json',out)
    return out

def launch():
    cfg=read('campaign.json')
    freeze('finish-protocol.json',protocol())
    state('waiting_for_repairs')
    while not (ROOT/'repair-done.json').exists():
        ownership()
        check(not (ROOT/'repair-error.json').exists(),'repair controller stopped')
        p=read('progress.json')
        check(time.time()-p['time']<3600,'stalled repairs')
        state('waiting_for_repairs',active=p.get('active',[]),counts=p.get('counts',{}))
        time.sleep(12)
    with open('controller.lock','a') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX)
        check(protocol()==read('finish-protocol.json'),'protocol drift')
        check(read('progress.json')['status']!='running','unresolved dispatch')
        waves=collect(require_full=True)
        guard=fit_full(waves)
        traditional=refit8(waves)
        plan=read('plan-g2.json')
        jobs,assigned=schedule(plan,guard,traditional)
        lockdata=freeze('validation81-lock.json',dict(guard=digest(guard),r8=digest(traditional),
            train=digest(waves),fixed=guard['fixed'],assignment=assigned,jobs=digest(jobs),
            split='R8 held-out groups; historical R5.2 validation overlap'))
        check(not any((ROOT/'runs'/key(c)).exists() for c in jobs),'already started')
        state('preparing_validation',pairs=24,guard_rules=len(guard['rules']),
              r8_rules=len(traditional['rules']),jobs=len(jobs),policy=digest(lockdata))
        save('validation-ingress.json',route())
        gate.SLOTS=Admission(4,lambda:0)
        engine.setup()
        budget81.install()
        check(len(offline(jobs))==len(jobs),'incomplete validation preflight')
        check(protocol()==read('finish-protocol.json'),'changed validation inputs')
        ownership()
        state('validating',pairs=24,guard_rules=len(guard['rules']),jobs=len(jobs),assigned=8)
        runs=batch('validation81',jobs,cfg)
        tag=read('validation81-cases.json')['tag']
        a=results(jobs,assigned,tag,'learned')
        b=results(jobs,assigned,tag,'r8')
        state('finished' if a['matched']==b['matched']==8 else 'needs_inspection',pairs=24,
            matched=a['matched'],r8_matched=b['matched'],extra_physical_tokens=sum(z.get('physical',0) for z in runs),
            guard_rules=len(guard['rules']),recommendation=a['recommendation'])

if __name__=='__main__':
    os.umask(0o077)
    with open('finish.lock','a') as f:
        fcntl.flock(f,fcntl.LOCK_EX|fcntl.LOCK_NB)
        try:launch()
        except Exception:
            save('finish-error.json',dict(time=time.time(),error=traceback.format_exc()))
            raise
