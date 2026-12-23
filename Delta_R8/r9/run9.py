"""R9. Score-only semantic routing from complete, independently executed triples."""
import os,sys,time,fcntl,traceback,hashlib
from pathlib import Path
from collections import Counter
from check9 import paired,tested,signature
from plan9 import arm,order,stream81,engine,run8,ROOT,check,digest,read,save,freeze,key
from engine import SOURCE,lines
from run61 import LIMITS
from build9 import OLD,PIN
import learn9,train,budget81,audit9

def sources():
    ext={str(f.relative_to(ROOT)):hashlib.sha256(f.read_bytes()).hexdigest()
         for f in (ROOT/'finish').glob('*') if f.suffix in ('.py','.mjs')}
    return dict(inputs=digest(train.inputs()),extensions=digest(ext),signature=signature())

def boundary():
    check(ROOT==Path.cwd()==OLD.parent/'delta-r9-20261216','root')
    check(not any((r/f).exists() for r in (ROOT,OLD) for f in ('HOLD','STOP','USER-STOP')),'stop')
    check(digest(read(OLD/'campaign.json'))==PIN,'parent drift')
    p=read(OLD/'progress.json')
    check(not p['active'] and not p['waiting'] and p['status'] in ('complete','needs_inspection','finished'),'R83 still running')

def manifest():
    pre=read('checked9.json')
    check(pre['signature']==signature() and pre['paid']==0,'expired preflight')
    data=pre['ready']
    assigned=[d['row']['id'] for d in data]+[t for t,_ in pre['rejected']]
    check(sorted(assigned)==sorted(d['row']['id'] for d in read('replayed9.json')),'incomplete preflight')
    origin={d['row']['id']:d for d in read('bound9.json')}
    check(len({d['row']['id'] for d in data})==len(data),'duplicate')
    for d in data:
        check({k:v for k,v in d.items() if k not in ('opening','features')}==origin[d['row']['id']],'source')
        check(d['row']['benchmark']=='swegym' and all(tested(d,c) for c in paired([d])),'not verified')
    pool=[d for d in data if d['row']['split']=='train']
    # Keep genuine repeats and empty searches first. Never use a historical score for selection.
    train_set=(order(x for x in pool if x['tail']['signal']!='inspection')+
               order(x for x in pool if x['tail']['signal']=='inspection'))[:16]
    valid=order(x for x in data if x['row']['split']=='validation')[:8]
    groups=lambda ds:{x['row']['group'] for x in ds}
    check(train_set and valid and groups(train_set).isdisjoint(groups(valid)),'split')
    cfg=dict(name='R9-same-checkpoint',source=SOURCE,parent=PIN,metric='official_pass_only',
        actions=['continue','deepen','contrast'],selection='repeat_or_miss_first',checks=digest(pre),
        train=len(train_set),validation=len(valid),maximum_jobs=len(train_set)*3+len(valid)*2,
        train_ids=[x['row']['id'] for x in train_set],validation_ids=[x['row']['id'] for x in valid],
        **sources(),**LIMITS)
    return cfg,train_set,valid

def inspect(c,z,tag,d):
    k=key(c)
    a=ROOT/'runs'/k/'child/audit'
    exp=digest([tag,c['task'],c['policy']])
    action=c['policy']['r6']['r7']['arm']
    base=dict(action=action,job=k,experiment=exp,opening=d['opening'])
    if z['status']=='error':
        return dict(base,status='error',reason=z.get('reason'))
    check(z['status']=='scored' and z['experiment']==exp and z==read(a.parents[1]/'outcome.json')
          and read(a.parents[1]/'source.json')==dict(campaign=tag,case=c),'source mismatch')
    b=read(a/'fork9-proof.json')
    check(b['verified'] and b['task']==c['task'] and b['experiment']==exp and b['opening']==d['opening']
          and b['action']==action and b['view']['features']==d['features']
          and b['view']['tail']==d['tail']['sha'] and b['number']==d['tail']['at']+1,'fork mismatch')
    receipt=read(a/'official.json')
    check(receipt['id']==c['task'] and receipt['score']==z['candidate']['score'] in (0,1),'grade')
    ev=lines(a/'provider-events.jsonl')
    first=next(e for e in ev if e['event']=='request')
    check(first['experiment']==exp and first['logical_request']==b['number'] and
          first['role']==b['first']==('solver' if action=='continue' else 'semantic_planner'),'first request')
    journal=lines(next((a/'kz').glob('*.jsonl')))
    ready,=[e for e in journal if e['event']=='fork9_ready']
    check(ready['view']==b['view'] and ready['action']==action,'journal')
    applied=any(e['event']=='fork9_selected' and e['opening']==b['opening'] for e in journal)
    # Intention to treat. Invalid proposals that fell back to native still count.
    return dict(base,status='scored',score=int(receipt['score']),review_selected=applied,
                versions=z['candidate']['versions'])

def execute(name,ds,cases,cfg):
    boundary()
    check(all(cfg[k]==v for k,v in sources().items()),'drift')
    tag=digest([cfg,name,cases])
    out=run8.batch(name,cases,cfg)
    by_id={d['row']['id']:d for d in ds}
    rows={}
    for c,z in zip(cases,out,strict=True):
        task=c['task'];d=by_id[task]
        row=rows.setdefault(task,dict(task=task,domain=c['domain'],group=d['row']['group'],
            split=d['row']['split'],opening=d['opening'],features=d['features']))
        check(c['slot'] not in row and c['policy']['r6']['r7']['fork9']['expected']==row['opening'],'duplicate')
        row[c['slot']]=inspect(c,z,tag,d)
    return list(rows.values())

def run(mode):
    boundary()
    cfg,training,val=manifest()
    planned=paired(training)
    print('SCOPE',cfg['train'],cfg['validation'],Counter(d['tail']['signal'] for d in training),
          Counter(tuple(d['features'].values()) for d in training),digest(cfg),flush=True)
    if mode=='check':
        check(not (ROOT/'campaign.json').exists(),'started')
        verified_histories=audit9.audit(training+val)
        check(verified_histories==len(training)+len(val),'incomplete history check')
        save('armed9.json',dict(campaign=digest(cfg),route=run8.route(),paid=0,histories=verified_histories))
        return
    check(mode in ('start','resume') and read('armed9.json')['campaign']==digest(cfg),'admission')
    check((ROOT/'campaign.json').exists()==(mode=='resume'),'start conflict')
    run8.route()
    freeze('campaign.json',cfg)
    (ROOT/'runs').mkdir(exist_ok=mode=='resume')
    engine.setup()
    stream81.install()
    budget81.install()
    rows=freeze('train9-triples.json',execute('train9',training,planned,cfg))
    model=freeze('policy9.json',learn9.fit(rows))
    print('FIT',model['audit']['matched'],len(model['rules']),digest(model),flush=True)
    todo=[];assign={}
    for i,d in enumerate(val):
        act=learn9.choose(model,d['row']['benchmark'],d['features'])
        assign[d['row']['id']]=act
        pair=[arm(d,'continue','control')]
        if act!='continue':pair.append(arm(d,act,'learned'))
        todo.extend(pair[::-1] if i%2 else pair)
    freeze('validation9-policy.json',dict(policy=digest(model),actions=assign))
    if not any(v!='continue' for v in assign.values()):
        save('progress.json',dict(phase='fit',status='no_intervention',active=[],waiting=[],
             trained=model['audit']['matched'],rules=len(model['rules']),validation_jobs=0,time=time.time()))
        print('No validation state selects a change. Retain baseline.',flush=True)
        return
    pairs=execute('validation9',val,todo,cfg)
    for row in pairs:
        if assign[row['task']]=='continue':
            row['learned']=dict(row['control'],reused='control')
    freeze('validation9-pairs.json',pairs)
    report=learn9.evaluate(pairs,model)
    save('validation9-results.json',report)
    save('progress.json',dict(phase='validation9',status='complete' if not report['incomplete'] and
         not model['audit']['incomplete'] else 'needs_inspection',active=[],waiting=[],time=time.time(),
         trained=model['audit']['matched'],rules=len(model['rules']),report=report))
    print('DONE',report,flush=True)

if __name__ in ('__main__','__mp_main__'):stream81.install()
if __name__=='__main__':
    os.umask(0o077)
    with open('controller.lock','a') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        try:run(sys.argv[1])
        except Exception:
            save('controller-error.json',dict(time=time.time(),error=traceback.format_exc()))
            raise
