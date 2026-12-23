"""Take over waves 2-3 only, after a verified and fully drained execution pilot."""
import os,fcntl,sys,time,traceback
from pathlib import Path
import run82 as parent
from run82 import (check82,freeze,digest,read,ROOT,check,save,engine,run8,stream81,budget81,
                   validation8,cycle8,key,LIMITS,verified,offline,OLD,SOURCE)
from build83 import PILOT,PILOT_PIN,NEW
from unittest.mock import patch
import learn83
from collections import Counter

def boundary():
    check(ROOT==NEW==Path.cwd(),'wrong stage')
    check(not any((p/n).exists() for p in (OLD,ROOT,PILOT) for n in ('STOP','USER-STOP')),'operator stop')
    check(not (ROOT/'HOLD').exists() and not (OLD/'HOLD').exists(),'hold')
    tag=read(PILOT/'train-1-cases.json')['tag']
    check(read(PILOT/'HOLD')==dict(reason='finish_current_eight_then_adapt',next=ROOT.name,tag=tag)
          and digest(read(PILOT/'campaign.json'))==PILOT_PIN,'pilot boundary')
    p=read(PILOT/'progress.json')
    check(p['phase']=='train-1' and not p['waiting'] and p['experiment']==tag and
          not (PILOT/'train-2-cases.json').exists() and not p['counts'].get('error'),'pilot incomplete or drift')
    return p

def pilot_rows(plan,controls,partial=False):
    p=boundary()
    items=read(PILOT/'train-1-cases.json')
    expected=parent.training(plan,0,check82.seed())
    check(items['cases']==expected and items['tag']==digest([read(PILOT/'campaign.json'),'train-1',expected])
          and {d.name for d in (PILOT/'runs').iterdir()}==set(map(key,expected)),'pilot drift')
    rows=[]
    for c in expected:
        f=PILOT/'runs'/key(c)
        if partial and not (f/'outcome.json').exists():continue
        with patch.object(check82,'ROOT',PILOT):
            b=check82.audit_new(c,items['tag'])
        r=controls[c['task']]
        check(b['status']=='scored' and r['opening']==check82.opening(c) and
              r['candidate']['action']==b['action'],'unverified pilot')
        rows.append(dict(task=r['task'],group=r['group'],domain=r['domain'],split='train',opening=r['opening'],
                         control=dict(r['control'],physical=0,historical=True),candidate=b))
    if not partial:
        check(len(rows)==8 and not p['active'] and p['status']=='held' and p['counts']=={'scored':8},'drain')
    return rows

def fit(pilot,new,warm,gen):
    # Pilot outcomes guide the execution interface only. Route effects and
    # the fixed comparator are estimated from the new contract alone.
    model=check82.update(new,warm,gen) if new else dict(round=1,rules=[],parent=digest(gen))
    if not new:
        by_task={r['task']:r for r in warm+pilot}
        model['realization']=check82.forms82.fit(list(by_task.values()))
    else:
        model['fixed']=validation8.fixed(new)
    model['execution']=learn83.fit(pilot+new)
    model['pilot']=digest(pilot)
    return model

def apply(cases,model):
    for c in cases:
        p=c['policy']['r6']
        p['r7']['direct']=c['domain'] in model['execution']['direct'] and c['slot']!='control'
        p['reviewPolicy']=digest(p['r7'])
    return cases

def run(mode):
    check(mode in ('check','start','resume'),'bad mode')
    boundary()
    plan=read('plan-g2.json')
    check(plan==read(PILOT/'plan-g2.json')==read(OLD/'plan-g2.json'),'plan drift')
    seed=check82.seed()
    warm=sum(check82.from_frozen(),[])
    controls={r['task']:r for r in warm}
    validation=plan['validation']
    check(len(controls)==24 and len(set(validation))==8 and not set(controls).intersection(validation) and
          not {r['group'] for r in warm}.intersection(plan['descriptors'][t]['row']['group'] for t in validation),'split')
    base=dict(source=SOURCE,parent=PILOT_PIN,plan=digest(plan),seed=digest(seed),
              **parent.frozen_inputs(),**LIMITS)
    if mode=='check':
        check(not any(Path(n).exists() for n in ('armed83.json','campaign.json','runs')),'started')
        r=run8.route()
        interim=pilot_rows(plan,controls,True)
        model=fit(interim,[],warm,seed)
        # Exercise both interfaces in a zero-charge rehearsal. The dispatch
        # manifest is generated only from the complete pilot, never this dry run.
        model['execution']['direct']=['appworld','swegym']
        model['preflight_only']=True
        jobs=apply(parent.training(plan,1,model),model)
        check(len(jobs)==8 and all(c['policy']['r6']['r7']['direct'] for c in jobs),'rehearsal')
        offline(jobs)
        check(all(verified(c) for c in jobs),'rehearsal failed')
        save('checked83.json',dict(base=digest(base),route=r,paid=0,rehearsal=8))
        print('CHECKED',len(interim),'scored in pilot',digest(base))
        return
    check(read('checked83.json')['base']==digest(base),'check drift')
    check(mode=='resume' or not (ROOT/'armed83.json').exists(),'duplicate')
    freeze('armed83.json',base)
    while True:
        p=boundary()
        if p['status']=='held' and not p['active']:break
        check(p['status']=='draining' and time.time()-p['time']<120,'inspect pilot')
        save('progress.json',dict(phase='waiting_pilot',time=time.time(),active=[],pilot=p))
        time.sleep(15)
    with (PILOT/'controller.lock').open('r') as lock:
        fcntl.flock(lock,fcntl.LOCK_SH)
        pilot=freeze('diagnostic-pairs.json',pilot_rows(plan,controls))
    model=freeze('r83-g1.json',fit(pilot,[],warm,seed))
    print('PILOT',len(pilot),model['execution']['direct'],flush=True)
    cfg=dict(base,name='R8.3-native-checks',opening=plan['generation'],pilot=digest(pilot),
             rounds=2,train=16,historical_controls=16,validation=8,maximum_jobs=40)
    run8.route()
    freeze('campaign.json',cfg)
    (ROOT/'runs').mkdir(exist_ok=mode=='resume')
    engine.setup()
    stream81.install()
    budget81.install()
    history=[]
    by_task={r['task']:r for r in warm+pilot}
    for i in (1,2):
        boundary()
        cases=apply(parent.training(plan,i,model),model)
        check(len(cases)==8 and all(c['task'] not in {r['task'] for r in pilot+history} for c in cases),'overlap')
        rows=parent.new_rows('train-'+str(i+1),cases,cfg,controls=controls)
        history.extend(rows)
        model=freeze('r83-g'+str(i+1)+'.json',fit(pilot,history,list(by_task.values()),model))
        print('UPDATE',i+1,model['audit']['paired'],len(model['rules']),model['execution']['direct'],flush=True)
    check(model['round']==3 and model['audit']['paired']==16,'incomplete training')
    boundary()
    cases,aliases=cycle8.validation(plan,model)
    apply(parent.realize(cases,model),model)
    freeze('validation-lock83.json',dict(generation=digest(model),aliases=aliases,fixed=model['fixed'],
           assignments=digest(cases),diagnostic_replication=True))
    rows=parent.new_rows('validation',cases,cfg,aliases=aliases)
    report=validation8.evaluate(rows)
    report.update(diagnostic_replication=True,rule_count=len(model['rules']),direct=model['execution']['direct'])
    if not model['rules']:
        report['recommendation'].update(eligible=False,decision='retain_parent')
        report['recommendation']['reasons'].append('no_selection_rules')
    save('validation-results.json',report)
    save('progress.json',dict(phase='validation',status='complete' if report['matched']==8 else 'needs_inspection',
         time=time.time(),active=[],waiting=[],pilot=8,trained=16,matched=report['matched'],
         rules=len(model['rules']),recommendation=report['recommendation']))
    print('DONE',report['recommendation'],flush=True)

if __name__ in ('__main__','__mp_main__'):
    stream81.install()
if __name__=='__main__':
    os.umask(0o077)
    with open('controller.lock','a') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        try:run(sys.argv[1])
        except Exception:
            save('controller-error.json',dict(time=time.time(),error=traceback.format_exc()))
            raise
