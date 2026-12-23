"""Second independent R6.1.1 wave. Reuse settled native controls, not their workspaces."""
import fcntl, os, sys, time, traceback
from collections import Counter
from run61 import (engine, train, ROOT, BASE, R6, ORIGIN, GEN, SOURCE, LIMITS, CAMPAIGN,
                   batch, bind, check, digest, feedback, fit_review, freeze, frozen_cases,
                   gate, key, offline, read, save, stopped, training_cases, verified, Admission)

PATCH=ROOT.parent/'delta-r611-20261216'
FIRST=ROOT.parent/'delta-r61-20261216'
PATCH_ID='77e6e96f046f597b1eb39f6a793bf000504fe3accd35cebac3e9589e36bc5267'


def held():
    return stopped() or any((p/'HOLD').exists() for p in (PATCH,FIRST))


def reserve():
    # The two jobs on the preceding controller are strictly sequential.
    prev=read(PATCH/'progress.json')
    if prev['status'] in ('complete','needs_inspection') and prev.get('active')==[]:
        return 0
    return 1


def prior(rows,screen):
    first=feedback(read(FIRST/'train-results.json')['rows'])
    file=PATCH/'review-next.json'
    if file.exists():
        snapshot=read(file)
        extra=feedback(read(PATCH/'post-results.json')['rows'])
        check(first+extra==snapshot['feedback'] and digest(fit_review(rows,screen,first+extra))==snapshot['id'],
              'training feedback provenance')
        return first+extra
    check(first==read(FIRST/'review-next.json')['feedback'],'training snapshot')
    return first


def prepare():
    check(ROOT.name=='delta-r611-wave2-20261216' and not held(),'hold or path')
    patch,first=read(PATCH/'campaign.json'),read(FIRST/'campaign.json')
    check(digest(patch)==PATCH_ID and digest(first)==patch['prior'] and
          digest(read(BASE/'campaign.json'))==CAMPAIGN and patch['source']==SOURCE,'source drift')
    check(all(patch[k]==v for k,v in LIMITS.items()) and
          (gate.PEER,gate.MODEL,gate.ENDPOINT)==(patch['peer'],patch['model'],patch['endpoint']),'config')
    inputs=train.inputs()
    base={**inputs,'hashes':dict(inputs['hashes'])}
    base['hashes'].pop('wave2.py')
    check(digest(base)==patch['inputs'],'runtime drift')
    history=read('history-r6.json')
    rows=history['rows']
    screen=read('screen61.json')
    check(digest(history)==first['history']==read(R6/'campaign.json')['history'] and
          digest(screen)==first['observations'] and digest(read('generation-2.json'))==GEN,'training drift')
    fresh=prior(rows,screen)
    path=ROOT/'prior.json'
    old=read(path) if path.exists() else freeze('prior.json',fresh)
    check(old==fresh[:len(old)],'changed prior')
    learned=fit_review(rows,screen,old)
    freeze('review-initial.json',learned)
    earlier=read(FIRST/'plan-g2.json')
    patch_plan=read(PATCH/'plan-g2.json')
    check(digest(earlier)==first['plan'] and digest(patch_plan)==patch['plan'],'previous plan')
    seen={x['task'] for x in earlier['train']+earlier['validation']+patch_plan['cases']}
    candidates=[dict(r,hits=[x for x in r['hits'] if x['kind'] in ('cycle','interleaved')])
                for r in screen if r['task'] not in seen]
    training=[]
    for c in training_cases(rows,screen,candidates):
        check(c['control_arm']=='parent' and c['action']=='native','training control')
        model=fit_review(rows,screen,old,exclude=c['row']['group'])
        training.append(bind(c,model))
    old_by_id={r['task']:r for r in read(BASE/'results.json')['rows']}
    count=Counter()
    validation=[]
    # Fixed hash order within repository. Do not select by grade or token usage.
    for c in sorted(frozen_cases(),key=lambda c:digest(c['task'])):
        task=c['task']
        record=old_by_id[task]
        repo=c['row']['group']
        if (c['domain']!='swegym' or task in seen or c['action']!='native' or
            record['status']!='scored' or count[repo]>=2):
            continue
        check(c['row']['split']=='validation' and c['status']=='pending' and
              c['prefix']==record['prefix'] and c['policy']==record['policy'],'diagnostic control')
        count[repo]+=1
        validation.append(bind(c,learned))
    cases=training+validation
    check(len(training)==len(validation)==4 and len({c['task'] for c in cases})==8 and
          len({c['row']['group'] for c in cases})==6 and all(c['review'] for c in cases),'scope')
    check(all(not (root/'runs'/key(c)).exists() for c in cases for root in (FIRST,PATCH)),'duplicate')
    plan=freeze('plan-g2.json',dict(train=training,validation=validation))
    cfg=dict(version='R6.1.1-wave2',source=SOURCE,opening=GEN,predecessor=PATCH_ID,
        history=digest(history),observations=digest(screen),prior=digest(old),review=digest(learned),
        plan=digest(plan),inputs=digest(inputs),**LIMITS)
    return cfg,plan,rows,screen


def main(mode):
    cfg,plan,rows,screen=prepare()
    cases=plan['train']+plan['validation']
    print('PLAN',digest(cfg),[c['task'] for c in cases],flush=True)
    if mode=='check':
        check(not (ROOT/'campaign.json').exists(),'already active')
        passed=offline(cases)
        check(len(passed)==8,'resolve offline mismatches before launch')
        save('checked.json',dict(experiment=digest(cfg),route=gate.verify(),passed=[c['task'] for c in passed]))
        return
    check(mode=='start' and read('checked.json')['experiment']==digest(cfg) and
          all(verified(c) for c in cases) and not held(),'preflight or hold')
    proof=gate.verify()
    check(proof['peer']==cfg['peer'] and not proof['fallback'],'route')
    freeze('campaign.json',cfg)
    save('ingress-start.json',proof)
    gate.SLOTS=Admission(4,reserve)
    (ROOT/'runs').mkdir(exist_ok=True)
    engine.setup()
    trained=batch('train',plan['train'],cfg)
    check(not held(),'hold')
    added=feedback(trained)
    if not added:
        save('progress.json',dict(status='needs_inspection',phase='train',reason='no scores',time=time.time()))
        return
    path=ROOT/'review-next.json'
    updates=read(path)['feedback'] if path.exists() else prior(rows,screen)+added
    check(updates[-len(added):]==added,'feedback drift')
    model=fit_review(rows,screen,updates)
    freeze('review-next.json',dict(parent=cfg['review'],feedback=updates,model=model,id=digest(model)))
    val=[bind(c,model) for c in plan['validation']]
    if not model['rules']['swegym']:
        save('progress.json',dict(status='withdrawn',phase='validation',time=time.time()))
        return
    if not all(verified(c) for c in val):
        save('progress.json',dict(status='preflight',phase='validation',time=time.time()))
        offline(val)
    check(not held(),'hold')
    gate.verify()
    diagnosed=batch('validation',val,cfg)
    failed=[r['task'] for r in trained+diagnosed if r['status']!='scored']
    save('progress.json',dict(status='needs_inspection' if failed else 'complete',time=time.time(),
          errors=failed,active=[],waiting=[],review=digest(model),training=read('train-results.json')['summary'],
          validation=read('validation-results.json')['summary']))


if __name__=='__main__':
    os.umask(0o077)
    check(sys.argv[1:] in (['check'],['start']),'mode')
    with open('controller.lock','a') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        try:main(sys.argv[1])
        except Exception:
            save('interruption.json',dict(time=time.time(),error=traceback.format_exc()[-1400:]))
            raise
