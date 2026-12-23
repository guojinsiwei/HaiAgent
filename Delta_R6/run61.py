"""R6.1. Bounded training, refit, then deployment to the frozen diagnostic split."""
import json, os, sys, time, subprocess, fcntl, traceback, multiprocessing
from concurrent.futures import ThreadPoolExecutor, ProcessPoolExecutor, wait, FIRST_COMPLETED
import train, engine
from engine import check, digest, read, save, lines, ROOT, gate, NATIVE, SOURCE
from admission import Admission
from freeze_g2 import GEN, TRAIN, R6, ORIGIN, frozen_cases
from preflight_g2 import key, verify, signature
from launch_g2 import execute
from protocol_r6 import anchor
from learn61 import fit_review, trace
from report import report
from build61 import BASE, CAMPAIGN

DIAGNOSTIC = ('bokeh__bokeh-13636','getmoto__moto-7177','bokeh__bokeh-13443','bokeh__bokeh-13422')
LIMITS=dict(max_requests=400,max_tools=600,wall=7200,limit_cny=50,workers=8,api_slots=4,
            model='gpt-6.2-sol',effort='low',endpoint='https://api-cn.relaycore.cn/v1/responses',peer='86.53.207.207')


def stopped():
    return any((p/'HOLD').exists() for p in (ROOT,BASE,R6,ORIGIN,BASE.with_name(BASE.name+'-pair')))


def freeze(path,value):
    return train.locked(ROOT/path,value)


def bind(case,learned):
    # The original G2 ID identifies the opening only. The new review artifact
    # has its own digest in the policy, runtime record and dispatch manifest.
    kinds=learned['rules'][case['domain']]
    case['review']=bool(kinds)
    case['policy']['r6'].update(review=bool(kinds),reviewKinds=kinds,reviewPolicy=digest(learned))
    return case


def training_cases(rows,screen,post=None):
    pool={r['id']:r for r in train.available(train.pool()) if r['split']=='train'}
    idx={x['task']:x for x in rows}
    choices=[]
    for rec in (screen if post is None else post):
        r=idx[rec['task']]
        if r['domain']!='swegym' or r[rec['arm']]['policy'][r['state']]!='native':
            continue
        for q in rec['hits']:
            if q['kind'] not in (('cycle','interleaved') if post is None else ('cycle','interleaved','revisit')):
                continue
            choices.append((q['kind']!='cycle',q['revision'],digest(r['task']),r['task'],rec['arm'],q['kind']))
    groups=set()
    for _,_,_,task,arm,kind in sorted(choices):
        r=idx[task]
        if r['group'] in groups or task not in pool:
            continue
        learned=fit_review(rows,screen,exclude=r['group'])
        if kind not in learned['rules']['swegym']:
            continue
        row=pool[task]
        check(row['group']==r['group'] and r['split']=='train','training split')
        audit,p,x=anchor(r)
        official=read(audit.parent.parent/arm/'audit/official.json')
        costs=read(audit.parent.parent/arm/'audit/pair-transport.json')
        check(official['id']==task and official['score']==x[arm]['score'] and costs['ok'] and
              not costs.get('unsettled') and x[arm]['physical']==costs['tokens'],'historical control')
        origin=dict(experiment=x['experiment'],prefix_sha256=p['sha'],state_sha256=p['state_sha'])
        # Match the original native opening. This isolates the added review,
        # without claiming later observed states are necessarily identical.
        program=dict(mode='train',state=r['state'],context=r['context'],expected='native',
                     generation=GEN,rules=[],origin=origin)
        case=dict(task=task,domain='swegym',row=row,path=str(audit.parent.parent),prefix=p,
                  action='native',policy={**NATIVE,'r6':program},source='fresh',status='pending',
                  physical=0,requested=0,environment=x[arm]['environment'],control_arm=arm,
                  native={k:x[arm][k] for k in ('tokens','score','versions')})
        groups.add(r['group'])
        yield bind(case,learned)
        if len(groups)==4:
            break


def diagnostic_cases(learned):
    originals={r['task']:r for r in read(BASE/'results.json')['rows']}
    cases=[]
    for c in frozen_cases():
        if c['task'] not in {'swegym:'+x for x in DIAGNOSTIC}:
            continue
        old=originals[c['task']]
        check(c['row']['split']=='validation' and c['status']=='pending' and old['status']=='scored'
              and c['prefix']==old['prefix'] and c['policy']==old['policy'],'unexpected diagnostic')
        cases.append(bind(c,learned))
    check(len(cases)==4,'diagnostic coverage')
    return cases


def verified(c):
    f=ROOT/'preflight'/key(c)/'result.json'
    if not f.exists():return False
    rec=read(f)
    return rec.get('ok') and rec.get('verified') and rec['signature']==signature() and rec['paid']==0 and (
        rec['task'],rec['action'],rec['review'],rec.get('policy'))==(c['task'],c['action'],c['review'],digest(c['policy']))


def test_case(c):
    rec=verify(c)
    rec['policy']=digest(c['policy'])
    save(ROOT/'preflight'/key(c)/'result.json',rec)
    return (c['task'],rec['ok'],rec.get('reason'))


def offline(cases):
    todo=[c for c in cases if not verified(c)]
    if todo:
        # The post-training check must not inherit installed grading wrappers,
        # socket handles or the parent process's provider semaphore.
        with ProcessPoolExecutor(4,initializer=engine.setup,
                                 mp_context=multiprocessing.get_context('spawn')) as pool:
            for answer in pool.map(test_case,todo):
                print('OFFLINE',answer,flush=True)
    return [c for c in cases if verified(c)]


def prepare():
    check(ROOT.name=='delta-r61-20261216' and not stopped(),'wrong root or hold')
    check(digest(read(BASE/'campaign.json'))==CAMPAIGN and digest(read(R6/'campaign.json'))==TRAIN
          and all(read(d/'progress.json')['status']=='complete' for d in (R6,ORIGIN,BASE)),'prior campaign')
    old=read(BASE/'campaign.json')
    check(all(old[k]==v for k,v in LIMITS.items()) and (gate.PEER,gate.ENDPOINT,gate.MODEL)==
          tuple(LIMITS[k] for k in ('peer','endpoint','model')),'limits')
    h=read('history-r6.json')
    check(digest(h)==read(R6/'campaign.json')['history'] and digest(read('generation-2.json'))==GEN,'history drift')
    rows=h['rows']
    screen=read('screen61.json')
    check(len(screen)==268 and len(rows)==134,'training set')
    initial=fit_review(rows,screen)
    freeze('review-initial.json',initial)
    trainset=list(training_cases(rows,screen))
    diagnostics=diagnostic_cases(initial)
    check(len(trainset)==4 and len({c['task'] for c in trainset+diagnostics})==8,'scope')
    plan=dict(train=trainset,validation=diagnostics)
    freeze('plan-g2.json',plan)
    cfg=dict(version='R6.1',source=SOURCE,opening=GEN,history=digest(h),observations=digest(screen),
             review=digest(initial),inputs=digest(train.inputs()),plan=digest(plan),**LIMITS)
    return cfg,plan,rows,screen


def feedback(rows):
    rec=[]
    for z in rows:
        check(z['row']['split']=='train','holdout in feedback')
        if z['status']!='scored':continue
        rec.append(dict(task=z['task'],split='train',status=z['status'],group=z['row']['group'],
            origin=z['policy']['r6']['origin']['experiment'], first_action=z['action'],
            score=z['candidate']['score'],baseline=z['native']['score'],trace=z['trace']))
    return rec


def audit(z):
    a=ROOT/'runs'/key(z)/'child/audit'
    events=lines(next((a/'kz').glob('*.jsonl')))
    t,=[e for e in events if e['event']=='train_decision']
    check(t['reviewPolicy']==z['policy']['r6']['reviewPolicy'],'policy identity')
    z['trace']=trace(events)
    if z['trace']['delivered']:
        message,=[e for e in events if e['event']=='r6_review_delivered']
        check(bool(message.get('messageId')),'missing review message binding')
    check(z['requested']==int(z['trace']['requested']),'review accounting')
    check(read(a/'pair-identity.json')['source']==SOURCE,'wrong runtime')
    return z


def batch(name,cases,cfg):
    tag=digest([cfg,name,cases])
    freeze(name+'-cases.json',dict(tag=tag,cases=cases))
    table={c['task']:c for c in cases}
    todo=[]
    for c in cases:
        folder=ROOT/'runs'/key(c)
        if folder.exists():
            z=read(folder/'outcome.json')
            check(z['experiment']==digest([tag,c['task'],c['policy']]),'attempt conflict')
            table[c['task']]=audit(z) if z['status']=='scored' else z
        elif verified(c):todo.append(c)
        else:table[c['task']]=dict(c,status='error',reason='offline preflight')
    active={}
    def state(status):
        values=list(table.values())
        data=report(values)['summary']
        data.pop('changed_posthoc',None)
        data['stages']={k:sum(bool(z.get('trace',{}).get(k)) for z in values)
                        for k in ('requested','accepted','delivered','executed','feedback')}
        save(name+'-results.json',dict(rows=values,summary=data))
        save('progress.json',dict(phase=name,status=status,active=list(active.values()),
            waiting=[c['task'] for c in todo],time=time.time(),experiment=tag,summary=data))
    with ThreadPoolExecutor(8) as pool:
        while todo or active:
            for f in list(active):
                if not f.done():continue
                z=f.result()
                task=active.pop(f)
                table[task]=audit(z) if z['status']=='scored' else z
            while todo and len(active)<8 and not stopped():
                check(digest(train.inputs())==cfg['inputs'] and digest(read('campaign.json'))==digest(cfg),'drift')
                c=todo.pop(0)
                active[pool.submit(execute,c,tag)]=c['task']
            if not active:break
            state('running')
            wait(list(active),timeout=5,return_when=FIRST_COMPLETED)
    state('held' if stopped() else 'finished')
    check(not stopped() and not todo,'held')
    return list(table.values())


def main(mode):
    cfg,plan,rows,screen=prepare()
    print('PLAN',digest(cfg),[c['task'] for c in plan['train']],flush=True)
    if mode=='check':
        check(not (ROOT/'campaign.json').exists(),'already dispatched')
        actual=json.loads(subprocess.check_output(['assets/node/bin/node','screen61.mjs']))
        check(actual==screen,'training screen drift')
        passed=offline(plan['train']+plan['validation'])
        check(len(passed)==8,'resolve preflight before payment')
        save('checked.json',dict(experiment=digest(cfg),route=gate.verify(),passed=[c['task'] for c in passed]))
        return
    check(mode=='start' and read('checked.json')['experiment']==digest(cfg),'preflight mismatch')
    check(not stopped(),'held')
    check(all(verified(c) or (ROOT/'runs'/key(c)).exists() for c in plan['train']),'training preflight')
    route=gate.verify()
    check(route['peer']==cfg['peer'] and not route['fallback'],'route')
    freeze('campaign.json',cfg)
    save('ingress-start.json',route)
    gate.SLOTS=Admission(4,lambda:0)
    (ROOT/'runs').mkdir(exist_ok=True)
    engine.setup()
    trained=batch('train',plan['train'],cfg)
    updates=feedback(trained)
    learned=fit_review(rows,screen,updates)
    freeze('review-next.json',dict(parent=cfg['review'],feedback=updates,model=learned,id=digest(learned)))
    if not updates:
        return save('progress.json',dict(status='needs_inspection',phase='train',reason='no scores',time=time.time()))
    cases=diagnostic_cases(learned)
    # A changed generation requires a new isolated, unbilled fork proof.
    if any(not verified(c) for c in cases):
        save('progress.json',dict(status='preflight',phase='validation',time=time.time()))
        offline(cases)
    check(not stopped(),'held')
    if not any(c['review'] for c in cases):
        return save('progress.json',dict(status='withdrawn',phase='validation',time=time.time()))
    gate.verify()
    diagnosed=batch('validation',cases,cfg)
    failures=[z['task'] for z in trained+diagnosed if z['status']!='scored']
    save('progress.json',dict(status='needs_inspection' if failures else 'complete',errors=failures,
                             active=[],waiting=[],time=time.time(),review=digest(learned),
                             training=read('train-results.json')['summary'],validation=read('validation-results.json')['summary']))


if __name__=='__main__':
    os.umask(0o077)
    check(sys.argv[1:] in (['check'],['start']),'check or start')
    with open('controller.lock','a') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        try:main(sys.argv[1])
        except Exception:
            save('interruption.json',dict(at=time.time(),error=traceback.format_exc()[-1400:]))
            raise
