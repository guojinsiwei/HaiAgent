"""R8.2 paired replay. Each new training intervention shares a verified native prefix.
Only training outcomes can update rules. The validation comparison starts after freeze.
"""
import fcntl,os,sys,time,traceback,hashlib
from pathlib import Path
sys.path.insert(1,str(Path(__file__).resolve().parent/'finish'))
import engine,plan8,train,run8,check82,cycle8,validation8,stream81,budget81
from engine import ROOT,check,digest,read,save,SOURCE
from run61 import freeze,LIMITS,verified,offline,key
from preflight_g2 import signature
from stage82 import TARGET,OLD,PIN

def realize(cases,model):
    for c in cases:
        r=c['policy']['r6']
        r['r7']['rewrite']=list(model['realization']['rewrite'])
        r['reviewPolicy']=digest(r['r7'])
    return cases

def training(plan,i,model):
    w=plan['waves'][i]
    return realize([plan8.case(plan['descriptors'][w[j]['task']],w[j]['action'],model,'candidate')
                    for j in (0,1,4,5,2,3,6,7)],model)

def frozen_inputs():
    aux={str(p.relative_to(ROOT)):hashlib.sha256(p.read_bytes()).hexdigest()
         for p in (ROOT/'finish').glob('*') if p.suffix in ('.py','.mjs')}
    return dict(inputs=digest(train.inputs()),extensions=digest(aux),signature=signature())

def new_rows(name,cases,cfg,controls=None,aliases=None):
    check(frozen_inputs()=={k:cfg[k] for k in ('inputs','extensions','signature')},'input drift')
    out=run8.batch(name,cases,cfg)
    tag=digest([cfg,name,cases])
    table={}
    for c,z in zip(cases,out,strict=True):
        t=c['task'];slot=c['slot'];op=check82.opening(c)
        row=table.setdefault(t,dict(task=t,domain=c['domain'],group=c['row']['group'],
                                 opening=op,split=c['row']['split']))
        check(row['opening']==op and slot not in row,'pair drift')
        if controls is not None:
            prev=controls[t]
            check(row['split']=='train' and prev['opening']==op and prev['candidate']['action']==c['policy']['r6']['r7']['arm']
                  and prev['group']==row['group'] and prev['domain']==row['domain'],'control drift')
            row['control']=dict(prev['control'],physical=0,historical=True)
        if z['status']=='error':
            row[slot]=dict(status='error',reason=z['reason'],job=key(c),observed=False,features=None,
                           action=c['policy']['r6']['r7']['arm'],physical=z.get('physical',0))
        else:
            row[slot]=check82.audit_new(c,tag)
    for t,src in (aliases or {}).items():
        row=table[t]
        check(src in ('control','fixed') and 'learned' not in row,'alias')
        row['learned']=dict(row[src],physical=0,reused=src)
    return freeze(name+'-pairs.json',list(table.values()))

def run(mode):
    check(ROOT==Path.cwd()==TARGET and mode in ('check','start','resume'),'invalid invocation')
    check(not any((d/f).exists() for d in (ROOT,OLD) for f in ('HOLD','USER-STOP','STOP')),'held')
    check(digest(read(OLD/'campaign.json'))==PIN,'parent changed')
    plan=read('plan-g2.json')
    check(plan==read(OLD/'plan-g2.json'),'plan drift')
    model=check82.seed()
    warm=sum(check82.from_frozen(),[])
    controls={r['task']:r for r in warm}
    check(len(controls)==24 and len(set(plan['validation']))==8 and not set(controls).intersection(plan['validation'])
          and not {r['group'] for r in warm}.intersection(plan['descriptors'][t]['row']['group'] for t in plan['validation']),'split')
    cfg=dict(name='R8.2-execution',source=SOURCE,parent=PIN,opening=plan['generation'],plan=digest(plan),
             warm=digest(model),rounds=3,train=24,historical_controls=24,validation=8,maximum_jobs=48,
             **frozen_inputs(),**LIMITS)
    first=training(plan,0,model)
    check(len(set(map(key,first)))==len(first)==8,'first batch')
    if mode=='check':
        check(not (ROOT/'campaign.json').exists(),'live')
        route=run8.route()
        print('ROUTE',route['peer'],'frozen',digest(cfg),flush=True)
        offline(first)
        passed=sum(map(verified,first))
        print('OFFLINE',passed,flush=True)
        check(passed==8,'offline failure')
        save('checked82.json',dict(campaign=digest(cfg),verified=passed,route=route,paid=0))
        return
    check(read('checked82.json')['campaign']==digest(cfg) and all(map(verified,first)),'admission')
    check((ROOT/'campaign.json').exists()==(mode=='resume'),'start conflict')
    run8.route()
    freeze('campaign.json',cfg)
    (ROOT/'runs').mkdir(exist_ok=mode=='resume')
    engine.setup()
    stream81.install()
    budget81.install()
    history=[]
    model=freeze('r82-g0.json',model)
    for i in range(3):
        name='train-'+str(i+1)
        cases=training(plan,i,model)
        rows=new_rows(name,cases,cfg,controls=controls)
        history.extend(rows)
        model=check82.update(history,warm,model)
        model['fixed']=validation8.fixed(history)
        model=freeze('r82-g'+str(i+1)+'.json',model)
        print('UPDATE',i+1,model['audit']['paired'],len(model['rules']),model['realization']['rewrite'],flush=True)
    check(model['audit']['paired']==24,'incomplete training, inspect before validation')
    cases,aliases=cycle8.validation(plan,model)
    cases=realize(cases,model)
    freeze('validation-lock82.json',dict(generation=digest(model),aliases=aliases,fixed=model['fixed'],
                                        assignments=digest(cases),diagnostic_replication=True))
    rows=new_rows('validation',cases,cfg,aliases=aliases)
    report=validation8.evaluate(rows)
    report.update(diagnostic_replication=True,rule_count=len(model['rules']))
    if not model['rules']:
        report['recommendation'].update(eligible=False,decision='retain_parent')
        report['recommendation']['reasons'].append('no_selection_rules')
    save('validation-results.json',report)
    save('progress.json',dict(phase='validation',status='complete' if report['matched']==8 else 'needs_inspection',
         time=time.time(),active=[],waiting=[],trained=24,matched=report['matched'],rules=len(model['rules']),
         recommendation=report['recommendation']))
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
