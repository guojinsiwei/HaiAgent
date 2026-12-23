"""Post-advisory regression probe and isolated replacement of the settled transport failure."""
import os, fcntl, sys, time, json, subprocess, traceback
from run61 import (ROOT, SOURCE, GEN, LIMITS, engine, read, lines, digest, save, check, offline, gate, verified,
                   train, freeze, key, training_cases, diagnostic_cases, fit_review, feedback, batch, stopped,
                   R6, Admission, bind)
MAIN=ROOT.parent/'delta-r61-20261216'
PREVIOUS='e32d2e5af83c1c5102249c69733729e9f0e847e94d209400bda13d1ea9d5f055'
TARGET='swegym:bokeh__bokeh-13443'


def slots():
    p=read(MAIN/'progress.json')
    if p['status'] in ('complete','needs_inspection') and not p['active']:return 0
    if p['status']!='running' or p['phase']!='validation' or p['waiting'] or time.time()-p['time']>90:return 4
    return min(4,len(p['active']))


def eligible(c):
    d=MAIN/'runs'/key(c)
    z=read(d/'outcome.json')
    check(z['task']==c['task']==TARGET and z['status']=='error' and z['reason']=='gpt_response_id_changed'
          and z['prefix']==c['prefix'] and z['policy']==c['policy'],'fault mismatch')
    audit=d/'child/audit'
    ledger=lines(audit/'host-ledger.jsonl')
    calls=lines(audit/'provider-events.jsonl')
    ids=lambda events,name:[r['lease'] for r in events if r['event']==name]
    leases=ids(ledger,'reserved')
    check(len(leases)==len(set(leases))==2 and not (audit/'official.json').exists() and
          leases==ids(ledger,'settled')==ids(calls,'request')==ids(calls,'settlement_accepted') and
          not ids(ledger,'reconciliation_required') and not ids(calls,'release') and
          [r['code'] for r in calls if r['event']=='response']==['gpt_response_id_changed']*2,
          'unresolved or paid output delivered')


def launch(mode):
    check(ROOT.name=='delta-r611-20261216' and not stopped() and not (MAIN/'HOLD').exists(),'hold')
    prev=read(MAIN/'campaign.json')
    check(digest(prev)==PREVIOUS and all(prev[k]==v for k,v in LIMITS.items()) and
          (gate.PEER,gate.ENDPOINT,gate.MODEL)==(prev['peer'],prev['endpoint'],prev['model']),'limits')
    history=read('history-r6.json')
    screen=read('screen61.json')
    check(digest(history)==prev['history']==read(R6/'campaign.json')['history'] and digest(screen)==prev['observations'],'history')
    rows=history['rows']
    updates=feedback(read(MAIN/'train-results.json')['rows'])
    policy=fit_review(rows,screen,updates)
    check(policy==read(MAIN/'review-next.json')['model'],'frozen policy changed')
    post=read('post.json')
    probe=list(training_cases(rows,screen,post))
    check([r['task'] for r in probe]==['swegym:dask__dask-7305'] and
          not (MAIN/'runs'/key(probe[0])).exists(),'unexpected post-review target')
    val,=[c for c in diagnostic_cases(policy) if c['task']==TARGET]
    eligible(val)
    cases=[val,*probe]
    plan=freeze('plan-g2.json',dict(cases=cases))
    cfg=dict(version='R6.1.1',source=SOURCE,prior=PREVIOUS,opening=GEN,inputs=digest(train.inputs()),
             plan=digest(plan),screen=digest(post),review=digest(policy),**LIMITS)
    if mode=='check':
        check(not (ROOT/'campaign.json').exists(),'already launched')
        actual=json.loads(subprocess.check_output(['assets/node/bin/node','screen61.mjs','--post-advisory']))
        check(actual==post,'screen drift')
        passed=offline(cases)
        check(verified(val),'repair prefix')
        check(len(passed)==len(cases),'probe prefix')
        save('checked.json',dict(experiment=digest(cfg),route=gate.verify(),passed=[c['task'] for c in passed]))
        return
    check(mode=='start' and read('checked.json')['experiment']==digest(cfg) and all(map(verified,cases)),
          'preflight mismatch')
    check(not (ROOT/'runs').exists(),'duplicate dispatch')
    while slots()>=4:
        check(not stopped() and not (MAIN/'HOLD').exists(),'held')
        time.sleep(5)
    check(not stopped() and not (MAIN/'HOLD').exists() and digest(train.inputs())==cfg['inputs'],'held or drift')
    route=gate.verify()
    check(route['peer']==prev['peer'] and not route['fallback'],'route')
    freeze('campaign.json',cfg)
    save('ingress-start.json',route)
    gate.SLOTS=Admission(4,slots)
    (ROOT/'runs').mkdir()
    engine.setup()
    # Separate summaries. The repair uses the previously frozen policy. Its
    # result must never influence the post-advisory training feedback.
    fix=batch('repair',cases[:1],cfg)
    check(not (MAIN/'HOLD').exists(),'held')
    trial=batch('post',probe,cfg)
    next_feedback=updates+feedback(trial)
    model=fit_review(rows,screen,next_feedback)
    freeze('review-next.json',dict(id=digest(model),parent=digest(policy),feedback=next_feedback,model=model))
    save('progress.json',dict(status='complete' if all(r['status']=='scored' for r in fix+trial)
        else 'needs_inspection',active=[],waiting=[],time=time.time(),review=digest(model),
        repair=read('repair-results.json')['summary'],post=read('post-results.json')['summary']))


if __name__=='__main__':
    os.umask(0o077)
    with open('controller.lock','a') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        try:launch(sys.argv[1])
        except Exception:
            save('interruption.json',dict(at=time.time(),error=traceback.format_exc()[-1400:]))
            raise
