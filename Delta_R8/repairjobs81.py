"""Take over three queued training branches in the clean successor, once."""
import os, time, sys, fcntl, traceback
import train,engine,budget81
from run81 import (ROOT,PARENT,SOURCE,PIN,digest,check,read,save,lines,key,intact,
                   freeze,signature,route,offline,gate,Admission,LIMITS,batch)
from handoff81 import no_other_dispatch,REPAIR,REC,PREV,MARK
def ownership():
    intact();no_other_dispatch()
    check(read(PARENT/'HOLD')==MARK and read('transfer.json')['mark']==MARK,'queue ownership')
    p=read(PARENT/'progress.json')
    check(p['phase']=='train-3' and p['status'] in ('draining','held') and not p['waiting']
          and set(p['active'])<={'808b7922912c9c6947fe'},'unexpected parent')
    return p

def targets():
    cases=[];audit=[]
    for i in range(1,4):
        wave=read(PARENT/f'train-{i}-cases.json')
        for c in wave['cases']:
            k=key(c)
            if k not in REPAIR:continue
            d=PARENT/'runs'/k
            z=read(d/'outcome.json')
            check(c['row']['split']=='train' and read(d/'source.json')==dict(campaign=wave['tag'],case=c)
                and digest(z)==REPAIR[k] and z['reason']=='gpt_failed_missing_usage'
                and not (d/'child/audit/official.json').exists(),'not a recoverable job')
            ev=lines(d/'child/audit/provider-events.jsonl')
            bad,=[x for x in ev if x['event']=='reconciliation_required']
            error,=[x for x in ev if x['event']=='response' and x['lease']==bad['lease']]
            check(bad['output_delivered'] is False and error['error_code']=='server_error'
                 and error['usage_state']=='missing' and error['complete'] is False and
                 z['requests']==z['settled']+1,'unverified failure')
            cases.append(c)
            audit.append(dict(job=k,task=z['task'],slot=z['slot'],attempt=REPAIR[k],experiment=z['experiment'],
                              old_physical=z['physical'],unresolved_lease=bad['lease']))
    check(len(cases)==3 and {key(c) for c in cases}==set(REPAIR),'attempt set')
    return cases,audit

def configure():
    ownership()
    cases,old=targets()
    grade=budget81.verified_grade()
    freeze('mypy-official.json',grade)
    freeze('old-attempts.json',old)
    cfg=dict(name='R8.1-complete24',parent=PIN,source=SOURCE,plan=digest(read('plan-g2.json')),
        signature=signature(),inputs=digest(train.inputs()),regrade=digest(grade),
        replacements=digest(old),training_retries=3,validation_tasks=8,**LIMITS)
    return cases,cfg

def run(mode):
    cases,cfg=configure()
    check(not (ROOT/'campaign.json').exists(),'already started')
    if mode=='check':
        check(len(offline(cases))==3,'preflight')
        save('repair-checked.json',dict(cfg=digest(cfg),jobs=[key(c) for c in cases],route=route()))
        print('verified',len(cases),cfg['regrade'],flush=True);return
    check(mode=='start' and read('repair-checked.json')['cfg']==digest(cfg),'not admitted')
    with open(REC/'controller.lock','a') as oldlock:
        fcntl.flock(oldlock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        ownership()
        save('ingress-start.json',route())
        freeze('campaign.json',cfg)
        (ROOT/'runs').mkdir()
        # Reserve one call for the last old training branch until it exits.
        gate.SLOTS=Admission(4,lambda:len(read(PARENT/'progress.json')['active']))
        engine.setup()
        budget81.install()
        rows=batch('repair-training',cases,cfg)
        freeze('repair-done.json',dict(attempts=[dict(job=key(r),status=r['status'],
               experiment=r['experiment'],reason=r.get('reason')) for r in rows]))
        print('repair end',read('repair-done.json'),flush=True)

if __name__=='__main__':
    os.umask(0o077)
    with open('controller.lock','a') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        try:run(sys.argv[1])
        except Exception:
            save('repair-error.json',dict(time=time.time(),error=traceback.format_exc()))
            raise
