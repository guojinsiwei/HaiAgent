"""Follow live R8 training, freeze a guarded candidate, then test distinct policies only."""
import os, sys, time, fcntl, traceback
from collections import Counter
from pathlib import Path
import train, engine, plan8, guard81, validation8
from stage81 import PIN
from engine import ROOT, save, read, digest, check, lines, gate, SOURCE
from run61 import freeze, LIMITS, offline
from preflight_g2 import key, signature
from run8 import batch, route
from cycle8 import summarize
from admission import Admission

PARENT=ROOT.with_name('delta-r8-retry1-20261216')

def intact():
    check(ROOT.name in ('delta-r81-20261216','delta-r81-recovery-20261216','delta-r81-complete-20261216'),'root')
    check(all(not (d/k).exists() for d in (ROOT,PARENT) for k in ('STOP','USER-STOP'))
          and not (ROOT/'HOLD').exists(),'operator hold')
    if (PARENT/'HOLD').exists():
        from handoff81 import MARK
        check(ROOT.name==MARK['successor'] and (ROOT/'drain.json').samefile(PARENT/'HOLD')
              and read(PARENT/'HOLD')==MARK,'unrelated hold')
    cfg=read(PARENT/'campaign.json')
    check(digest(cfg)==PIN and cfg['plan']==digest(read('plan-g2.json')) and cfg['source']==SOURCE
          and all(cfg[k]==v for k,v in LIMITS.items()),'parent pin')
    plan8.ready()

def status(phase,**extra):
    save('watch.json',dict(phase=phase,time=time.time(),**extra))

def wait_for(file,phase):
    while not (PARENT/file).exists():
        intact()
        p=read(PARENT/'progress.json')
        check(p['status'] not in ('held','needs_inspection','complete') or (PARENT/file).exists(),'parent stopped')
        check(time.time()-p['time']<3600,'stale parent')
        status(phase,parent=p['phase'],active=len(p['active']),counts=p['counts'] if 'counts' in p else {})
        time.sleep(30)
    intact()
    return read(PARENT/file)

def training_data(plan,i):
    rows=wait_for(f'train-{i}-pairs.json',f'waiting_for_batch_{i}')
    expected={x['task']:x['action'] for x in plan['waves'][i-1]}
    check(len(rows)==8 and set(expected)=={r['task'] for r in rows},'changed assignment')
    for r in rows:
        t=r['task']; desc=plan['descriptors'][t]
        opening=digest([desc['prefix']['sha'],desc['prefix']['state_sha'],desc['environment']])
        check(r['split']==desc['row']['split']=='train' and r['opening']==opening and
              r['group']==desc['row']['group'] and r['domain']==desc['row']['benchmark']
              and r['candidate']['action']==expected[t],'train mismatch')
        for side in ('control','candidate'):
            a=r[side]
            if a['status']!='scored':continue
            job=a['job']
            check(len(job)==20 and all(x in '0123456789abcdef' for x in job),'job')
            folder=PARENT/'runs'/job
            z=read(folder/'outcome.json')
            check(z['status']=='scored' and z['task']==t and z['slot']==side and key(z)==job
                and z['candidate']['score']==a['score'] and z['candidate']['tokens']==a['tokens'],'score drift')
            if a.get('reviewed'):
                log=lines(next((folder/'child/audit/kz').glob('*.jsonl')))
                a['followed']=guard81.follow_through(log,a)
    return rows

def refit(history,previous,rows):
    # The incoming batch is assessed by the previous frozen model before refitting.
    audit=guard81.forecast(previous,previous['fixed'],rows) if previous['round'] else None
    seen=history+rows
    model=guard81.fit(seen)
    def code(m):return {digest([r['domain'],r['when']]):r['action'] for r in m['rules']}
    a,b=code(previous),code(model)
    return dict(round=previous['round']+1,parent=digest(previous),training=digest(seen),
        forecast=audit,fixed=validation8.fixed(seen),added=sum(a.get(k)!=v for k,v in b.items()),
        revoked=sum(b.get(k)!=v for k,v in a.items()),**model)

def schedule(plan,current,original):
    """Policy equivalence is decided before looking at any validation result."""
    todo=[];reuse={}
    def policy(m,d):
        return sorted(digest(x) for x in m['rules'] if x['domain']==d)
    for t in plan['validation']:
        desc=plan['descriptors'][t]
        d=desc['row']['benchmark']
        check(desc['row']['split']=='validation','held-out only')
        own=policy(current,d)
        if not own:reuse[t]='control'
        elif own==policy(original,d):reuse[t]='learned'
        else:todo.append(plan8.case(desc,'learned',current,'learned'))
    return todo,reuse

def assemble(all_rows,new,reuse):
    index={x['task']:x for x in new}
    check(len(index)==len(new) and not set(index)&set(reuse) and
        set(index)|set(reuse)=={r['task'] for r in all_rows},'missing or duplicate')
    result=[]
    for r in all_rows:
        t=r['task']
        if t in reuse:
            side=reuse[t]
            value=dict(r[side],physical=0,origin='R8.'+side)
            if side=='control':value['reused']='control'
        else:
            z=index[t]
            opening=digest([z['prefix']['sha'],z['prefix']['state_sha'],z['environment']])
            check(opening==r['opening'] and z['domain']==r['domain'] and r['group']==z['row']['group'],'new arm drift')
            value=summarize(z)
        result.append(dict(r,learned=value))
    return result

def run():
    intact()
    check(ROOT.name=='delta-r81-20261216','wrong controller')
    plan=read('plan-g2.json')
    cfg=freeze('protocol.json',dict(name='R8.1-guarded',parent=PIN,source=SOURCE,
          inputs=digest(train.inputs()),plan=digest(plan),signature=signature(),maximum_new_arms=8,**LIMITS))
    history=[]
    model=freeze('guard-g0.json',plan8.INIT)
    for i in range(1,4):
        rows=training_data(plan,i)
        model=freeze(f'guard-g{i}.json',refit(history,model,rows))
        history.extend(rows)
        print('FIT',i,model['audit']['paired'],len(model['rules']),model['added'],model['revoked'],flush=True)
    original=wait_for('r8-g3.json','freezing')
    check(model['fixed']==validation8.fixed(history) and model['round']==original['round']==3,'model')
    todo,reuse=schedule(plan,model,original)
    freeze('policy-lock.json',dict(candidate=digest(model),r8=digest(original),reuse=reuse,jobs=[key(c) for c in todo]))
    if model['audit']['paired']!=24:
        status('incomplete_training',pairs=model['audit']['paired']);return
    if not todo:
        status('no_distinct_policy',rules=len(model['rules']),extra_requests=0);return
    # R8 owns the whole worker/API pool until its official evaluation closes.
    wait_for('validation-results.json','waiting_for_original')
    for _ in range(20):
        p=read(PARENT/'progress.json')
        if p['status']=='complete' and not p['active']:break
        time.sleep(2)
    else:raise RuntimeError('original validation incomplete')
    intact()
    check(digest(train.inputs())==cfg['inputs'] and len(todo)<=cfg['maximum_new_arms'],'drift')
    check(not (ROOT/'campaign.json').exists() and not (ROOT/'runs').exists(),'already dispatched')
    save('route-start.json',route())
    freeze('campaign.json',cfg)
    (ROOT/'runs').mkdir()
    gate.SLOTS=Admission(4,lambda:0)
    engine.setup()
    status('validation',unique=len(todo))
    trials=batch('guard-validation',todo,cfg)
    rows=assemble(read(PARENT/'validation-pairs.json'),trials,reuse)
    freeze('guard-validation-pairs.json',rows)
    outcome=validation8.evaluate(rows)
    outcome['new_arms']=len(trials)
    outcome['reused_from_original']=reuse
    save('guard-results.json',outcome)
    status('finished',matched=outcome['matched'],recommendation=outcome['recommendation'])

if __name__=='__main__':
    os.umask(0o077)
    with open('controller.lock','a') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        try:run()
        except Exception:
            status('inspect',error=traceback.format_exc())
            raise
