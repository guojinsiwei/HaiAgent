"""One clean attempt per explicit, output-free server rejection in the R8 train split.
No repeat of an uncertain physical request. All old leases remain with R8.
"""
import os, sys, time, traceback, fcntl
import train, engine, guard81, validation8, plan8
from run81 import (ROOT,PARENT,PIN,read,save,lines,check,key,digest,freeze,intact,signature,
    LIMITS,SOURCE,training_data,refit,schedule,assemble,summarize,route,gate,Admission,batch,status,offline)

ORIGINAL=ROOT.with_name('delta-r81-20261216')

def rejected(c):
    folder=PARENT/'runs'/key(c)
    if not (folder/'outcome.json').exists():return
    z=read(folder/'outcome.json')
    if z['status']!='error' or z.get('reason')!='gpt_failed_missing_usage':return
    a=folder/'child/audit'
    check(c['row']['split']=='train' and read(folder/'source.json')['case']==c and
          not (a/'official.json').exists() and not (folder/'child/result.json').exists(),'existing score or assignment changed')
    ev=lines(a/'provider-events.jsonl')
    bad=[e for e in ev if e['event']=='reconciliation_required']
    if len(bad)!=1 or bad[0].get('output_delivered') is not False:return
    lost=bad[0]['lease']
    failures=[e for e in ev if e['event']=='response' and e['lease']==lost]
    if len(failures)!=1:return
    err=failures[0]
    if not (err.get('error_code')=='server_error' and err.get('usage_state')=='missing' and
            err.get('complete') is False and err.get('code')==z['reason']):return
    check(z['settled']+1==z['requests'] and ev[-1]['lease']==lost,'ledger')
    return dict(job=key(c),experiment=z['experiment'],outcome=digest(z),physical=z['physical'],
                original_lease=lost,unsettled=True)

def jobs():
    pairs=[]
    for i in range(1,4):
        f=PARENT/f'train-{i}-cases.json'
        if not f.exists():continue
        for c in read(f)['cases']:
            rec=rejected(c)
            if rec:pairs.append((c,rec))
    check(len({key(c) for c,_ in pairs})==len(pairs),'duplicate')
    return pairs

def validate():
    intact()
    check(ROOT.name=='delta-r81-recovery-20261216' and not (ORIGINAL/'HOLD').exists(),'hold')
    check(read(ORIGINAL/'protocol.json')['parent']==PIN,'parent mismatch')
    for name in ('guard81.py','frozen_delta/online.mjs','cycle8.py','trace8.py','learn8.py'):
        check((ROOT/name).read_bytes()==(ORIGINAL/name).read_bytes(),'policy changed')

def main(mode):
    validate()
    cfg=freeze('recovery-plan.json',dict(name='R8.1-training-recovery',parent=PIN,source=SOURCE,
        inputs=digest(train.inputs()),signature=signature(),maximum_new_validation=8,
        attempts_per_failed_train_branch=1,**LIMITS))
    if mode=='check':
        selected=[c for c,rec in jobs() if rec['job']=='7ea99ad4d23f9057a5a4']
        check(len(selected)==1 and len(offline(selected))==1,'failed recovery preflight')
        print('verified original branch in fresh environment, no paid requests')
        return
    check(mode=='wait' and not (ROOT/'campaign.json').exists(),'start conflict')
    while True:
        validate()
        p=read(PARENT/'progress.json')
        g=read(ORIGINAL/'watch.json')
        waiting=jobs()
        status('recovery_queued',waiting=[r['job'] for c,r in waiting],parent=p['phase'],active=len(p['active']))
        if p['status']=='needs_inspection' and not p['active'] and g['phase']=='incomplete_training':break
        check(p['status'] not in ('held','complete') and g['phase']!='inspect' and
              time.time()-p['time']<3600,'inspect primary')
        time.sleep(40)
    check(waiting and digest(train.inputs())==cfg['inputs'],'queue changed')
    plan=read('plan-g2.json')
    old=read(PARENT/'r8-g3.json')
    freeze('old-attempts.json',[r for c,r in waiting])
    save('route-start.json',route())
    freeze('campaign.json',cfg)
    (ROOT/'runs').mkdir()
    gate.SLOTS=Admission(4,lambda:0)
    engine.setup()
    status('recovery_running',count=len(waiting))
    attempts=batch('repair-training',[c for c,r in waiting],cfg)
    good={}
    for z in attempts:
        a=summarize(z)
        if a['status']!='scored':continue
        if a.get('reviewed'):
            log=lines(next((ROOT/'runs'/key(z)/'child/audit/kz').glob('*.jsonl')))
            a['followed']=guard81.follow_through(log,a)
        good[key(z)]=dict(a,recovery_experiment=z['experiment'])
    history=[]; model=plan8.INIT
    for i in range(1,4):
        rows=training_data(plan,i)
        for r in rows:
            for side in ('control','candidate'):
                a=r[side]
                if a['job'] in good:
                    check(a['status']=='error' and a['action']==good[a['job']]['action'],'valid result protected')
                    r[side]=good.pop(a['job'])
        freeze(f'train-{i}-repaired.json',rows)
        model=freeze(f'refitted-{i}.json',refit(history,model,rows))
        history.extend(rows)
    check(not good,'unmatched repair')
    todo,reuse=schedule(plan,model,old)
    freeze('policy-lock.json',dict(generation=digest(model),reuse=reuse,jobs=[key(c) for c in todo],
        comparator=old['fixed'],diagnostic_fixed=model['fixed']))
    if model['audit']['paired']!=24:
        status('incomplete_training',paired=model['audit']['paired']);return
    if not todo:
        status('no_distinct_policy',paired=24,rules=len(model['rules']));return
    validate()
    base=read(PARENT/'validation-pairs.json')
    check(len(base)==8 and all(x[k]['status']=='scored' for x in base for k in ('control','fixed')),'unpaired controls')
    status('validation',unique=len(todo))
    trials=batch('guard-validation',todo,cfg)
    rows=assemble(base,trials,reuse)
    freeze('guard-validation-pairs.json',rows)
    out=validation8.evaluate(rows)
    out.update(reused_from_original=reuse,additional_arms=len(trials),
               reference_fixed=old['fixed'],refit_fixed=model['fixed'])
    if model['fixed']!=old['fixed']:
        out['recommendation'].update(eligible=False,decision='retain_parent')
        out['recommendation']['reasons'].append('refit_fixed_differs_from_historical_comparator')
    save('guard-results.json',out)
    status('finished',matched=out['matched'],recommendation=out['recommendation'])

if __name__=='__main__':
    os.umask(0o077)
    with open('controller.lock','a') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        try:main(sys.argv[1])
        except Exception:
            status('inspect',error=traceback.format_exc())
            raise
