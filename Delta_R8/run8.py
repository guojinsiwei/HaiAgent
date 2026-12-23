"""R8. One exclusive controller, 3 training rounds and a locked-out comparison."""
import os, sys, time, fcntl, traceback
from concurrent.futures import ThreadPoolExecutor, wait, FIRST_COMPLETED
from collections import Counter
import engine, train, plan8
from engine import ROOT, read, save, digest, check, gate, SOURCE
from admission import Admission
from preflight_g2 import signature, key
from run61 import LIMITS, freeze, offline, verified
from run7 import held
from launch_g2 import execute
from cycle8 import join, update, validation
from validation8 import evaluate

def route():
    plan8.ready()
    r=gate.verify()
    check(r['peer']==LIMITS['peer'] and not r['fallback'] and
          all(x['country']=='GB' for x in r['origins']),'route drift')
    return r

def batch(name,cases,cfg):
    tag=digest([cfg,name,cases])
    freeze(name+'-cases.json',dict(tag=tag,cases=cases))
    pending=[];results={};active={}
    def snapshot(status):
        save('progress.json',dict(phase=name,status=status,time=time.time(),experiment=tag,
            active=list(active.values()),waiting=[key(x) for x in pending],
            counts=dict(Counter(x['status'] for x in results.values())),
            passes=sum(z.get('candidate',{}).get('score',0) for z in results.values())))
    check(len(set(map(key,cases)))==len(cases),'duplicate assignment')
    for c in cases:
        path=ROOT/'runs'/key(c)
        if path.exists():
            check((path/'outcome.json').exists(),'inspect unfinished attempt')
            z=read(path/'outcome.json')
            check(z['experiment']==digest([tag,c['task'],c['policy']]),'attempt mismatch')
            results[key(c)]=z
        else:pending.append(c)
    if pending:
        snapshot('offline')
        offline(pending)
        bad={x['task'] for x in pending if not verified(x)}
        for x in pending:
            if x['task'] in bad:
                results[key(x)]=dict(x,status='error',reason='offline preflight or unmatched peer')
        pending=[x for x in pending if x['task'] not in bad]
        check(len(bad)<3,'repeated offline failure')
        save(name+'-route.json',route())
    def stop():
        return held() or (plan8.BASE/'HOLD').exists() or (ROOT/'HOLD').exists()
    with ThreadPoolExecutor(8) as pool:
        while pending or active:
            for f in list(active):
                if not f.done():continue
                z=f.result()
                results[active.pop(f)]=z
            failures=Counter(x.get('reason') for x in results.values() if x['status']=='error'
                             and not x.get('reason','').startswith('offline'))
            if max(failures.values(),default=0)>=3 and not (ROOT/'HOLD').exists():
                save('HOLD',dict(reason='repeated engineering failures',errors=failures))
            while pending and len(active)<8 and not stop():
                check(digest(train.inputs())==cfg['inputs'] and digest(read('campaign.json'))==digest(cfg),'source drift')
                c=pending.pop(0)
                check(verified(c),'preflight changed')
                active[pool.submit(execute,c,tag)]=key(c)
            snapshot('draining' if stop() else 'running')
            if not active:break
            wait(active,timeout=5,return_when=FIRST_COMPLETED)
    snapshot('held' if stop() else 'finished')
    check(not stop() and len(results)==len(cases),'held')
    return [results[key(c)] for c in cases]

def run(mode):
    plan=read('plan-g2.json')
    check(plan['source']==SOURCE and plan==plan8.prepare(),'plan drift')
    cfg=dict(name='R8-context-memory',source=SOURCE,opening=plan['generation'],inputs=digest(train.inputs()),
        plan=digest(plan),signature=signature(),rounds=3,train=24,validation=8,maximum_jobs=72,**LIMITS)
    first=plan8.training(plan,0,plan8.INIT)
    check(all(map(verified,first)) and len(first)==16,'first batch')
    if mode=='check':
        check(not (ROOT/'campaign.json').exists(),'live')
        save('checked.json',dict(verified=len(first),campaign=digest(cfg),route=route(),paid=0))
        print('CHECKED',digest(cfg));return
    check(mode in ('start','resume') and read('checked.json')['campaign']==digest(cfg),'admission')
    check((ROOT/'campaign.json').exists()==(mode=='resume'),'start conflict')
    freeze('campaign.json',cfg)
    (ROOT/'runs').mkdir(exist_ok=mode=='resume')
    gate.SLOTS=Admission(4,lambda:0)
    engine.setup()
    history=[]
    model=freeze('r8-g0.json',plan8.INIT)
    for i in range(3):
        name='train-'+str(i+1)
        cases=plan8.training(plan,i,model)
        # Submit both actions in the first half of each batch.
        cases=[c for n in (0,1,4,5,2,3,6,7) for c in cases[2*n:2*n+2]]
        rows=join(batch(name,cases,cfg))
        history.extend(freeze(name+'-pairs.json',rows))
        model=freeze('r8-g'+str(i+1)+'.json',update(history,model))
        print('UPDATE',i+1,model['audit']['paired'],len(model['rules']),model['changes'],digest(model),flush=True)
    cases,aliases=validation(plan,model)
    freeze('validation-lock.json',dict(generation=digest(model),aliases=aliases,fixed=model['fixed']))
    rows=join(batch('validation',cases,cfg),aliases)
    freeze('validation-pairs.json',rows)
    report=evaluate(rows)
    if model['audit']['paired']<24:
        report['recommendation'].update(eligible=False,decision='retain_parent')
        report['recommendation']['reasons'].append('incomplete_training')
    save('validation-results.json',report)
    save('progress.json',dict(phase='validation',status='complete' if report['matched']==8 and
        model['audit']['paired']==24 else 'needs_inspection',time=time.time(),active=[],waiting=[],
        trained=model['audit']['paired'],matched=report['matched'],rules=len(model['rules']),
        recommendation=report['recommendation']))
    print('DONE',report['recommendation'])

if __name__=='__main__':
    os.umask(0o077)
    with open('controller.lock','a') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        try:run(sys.argv[1])
        except Exception:
            save('controller-error.json',dict(time=time.time(),error=traceback.format_exc()))
            raise
