"""Lock the entire training census, propose once, and test the frozen program."""
import os,sys,fcntl,tempfile,subprocess,shutil,time,traceback,hashlib
from pathlib import Path
from collections import Counter
import engine,train,transport_g2
from engine import ROOT,read,save,check,digest
from boot10 import route,setup
import experiment10 as ex
from relay10 import Relay
from design10 import locked,hashfiles
from feedback11 import package,g
from scan11 import PREV,TASKS

def inherited():
    old=read(PREV/'campaign.json')
    check(digest(old)=='4b58b19614e7025cf5dfe1b5a14fbcf09be5a5d157cc05c801d7da01d4e667a3'
          and ex.signature()==old['source'] and engine.SOURCE==old['candidate']
          and ex.NATIVE==old['baseline'],'drift')
    names='source baseline candidate metric model effort peer endpoint wall max_requests max_tools limit_cny workers api_slots'
    cfg={k:old[k] for k in names.split()}
    index={x['id']:x for x in train.available(train.pool())}
    data=read('inventory11.json')
    rows=[index[k] for k in TASKS]
    check(TASKS==data['holdout'] and len(set(TASKS))==8 and
          all(x['split']=='validation' for x in rows) and
          not {r['group'] for r in rows}&{r['group'] for r in data['rows']},'split')
    for img in {x['image_id'] for x in rows}:check(ex.host.image_id(img)==img,'image drift')
    cfg.update(plan=dict(validation=rows),name=ROOT.name,max_jobs=16)
    return cfg

def code():
    return hashfiles([ROOT/'ops'/p for p in ('evolve11.py','feedback11.py','scan11.py',
        'trajectory_features11.py','transport10.py','relay_alias10.mjs','transport_g2.py',
        'alias_g2.mjs','test_recovery10.mjs','test_g2.mjs')])

def audit_config(cfg,program,tests):
    jobs=ex.cases(cfg,'validation',{'native':None,'r11':program})
    check(len(jobs)==16 and len({x['job'] for x in jobs})==16,'scope')
    tested=set()
    for c in jobs:
        j=engine.make(c['row'],'parent',c['experiment'],c['policy'])
        original=c['label']=='native'
        check(j['split']=='validation' and j['source']==(ex.NATIVE if original else engine.SOURCE)
              and all(j['prefix_'+k]==0 for k in ('seconds','tokens','requests','spent')),'job')
        key=(c['label'],j['benchmark'])
        if key in tested:continue
        tested.add(key)
        with tempfile.TemporaryDirectory(dir=ROOT) as tmp:
            d=Path(tmp)
            engine.prepare_files(j,d)
            if tests and not original and j['benchmark']=='swegym':
                for name in ('test_recovery10.mjs','test_g2.mjs'):
                    shutil.copyfile(ROOT/'ops'/name,d/name)
                    subprocess.run(['node',name],cwd=d,check=True,timeout=50)
    check(len(tested)==4,'arm coverage')

def prev_active():
    p=read(PREV/'progress.json')
    check(p['phase']=='validation' and not p.get('waiting') and not any((PREV/k).exists()
          for k in ('HOLD','USER-STOP','STOP')) and not ex.blocked(),'hold or pending queue')
    return len(p['active'])

def preflight(cfg):
    # Test the exact deployment interfaces with the prior, never paid, then
    # repeat the worker binding checks with the new program before any solves.
    trial=read(PREV/'generation-1.json')['candidates'][0]
    audit_config(cfg,trial,True)
    subprocess.run([sys.executable,'-B','-m','unittest','-q','test_diagnostics10',
                    'test_relay10','test_selection10','test_generate10'],check=True)
    proof=route()
    print('PREFLIGHT',proof,flush=True)
    save('preflight11.json',dict(source=code(),cfg=digest(cfg),route=proof))

def design(cfg):
    data,hist,stats=package()
    check(stats['scored']==513 and stats['tasks']==173 and stats['divergent']==10,'incomplete dataset')
    locked('evidence11.json',data)
    pin=locked('design11.json',dict(training=digest(data),inventory=digest(read('inventory11.json')),
        features=digest(read('features11.json')),history=digest(hist),stats=stats,
        cfg=digest(cfg),source=code(),round=3,candidates=1,objective='official_binary_only'))
    print('LOCKED',stats['scored'],stats['windows'],digest(pin),flush=True)
    while prev_active()>cfg['api_slots']-1:time.sleep(10)
    save('evolution-route11.json',route())
    client=Relay(ROOT/'generation',digest(pin),max_calls=12)
    def ask(prompt):
        check(not ex.blocked() and prev_active()<cfg['api_slots'] and code()==pin['source'],'busy or drift')
        sha=hashlib.sha256(prompt.encode()).hexdigest()
        locked('generation/input-'+sha+'.json',dict(hash=sha,rows=len(data[0]['rows']),
                   size=len(prompt.encode()),study=digest(pin)))
        print('SYNTHESIS',sha,len(prompt.encode()),flush=True)
        return client(prompt)
    programs=g.generate(None,data,hist,3,1,ask)
    program,=programs
    fingerprint=g.fingerprint(g.validate(program))
    frozen=locked('evolved11.json',dict(study=digest(pin),candidates=programs,behavior=fingerprint))
    print('EVOLVED',frozen,flush=True)
    return frozen

def accept(cfg,frozen):
    program,=frozen['candidates']
    check(g.fingerprint(program)==frozen['behavior'] and
          not any(x.rsplit(':',1)[-1] in program['diagnosis'] for x in TASKS),'candidate')
    subprocess.run(['node','--test','workflow10.test.mjs'],check=True,timeout=60,
                   env={**os.environ,'CANDIDATES':'evolved11.json'})
    hits=Counter()
    for x in read('features11.json')['rows']:
        for w in x['summary']['examples']:
            for i,r in enumerate(program['rules']):
                if set(r['when'])<=set(w['context']):
                    hits[str(i)]+=1
                    break
    print('HISTORICAL WINDOW MATCHES',hits,flush=True)
    cfg=dict(cfg,evolution=digest(frozen),harness=code())
    audit_config(cfg,program,False)
    check(cfg['source']==ex.signature() and read('design11.json')['source']==code(),'preflight drift')
    locked('accepted11.json',dict(hash=digest(cfg),sampled_window_matches=dict(hits),
           test_scope='mock operator execution, worker overlays and historical guard coverage only'))
    return cfg,program

def run(cfg,program):
    print('WAITING FOR R10 DRAIN',prev_active(),flush=True)
    while prev_active():time.sleep(12)
    with (PREV/'controller10.lock').open('r') as old:
        fcntl.flock(old,fcntl.LOCK_EX)
        check(prev_active()==0 and not (ROOT/'runs').exists() and read('accepted11.json')['hash']==digest(cfg)
              and cfg['harness']==code() and read('evolved11.json')['candidates']==[program],'not ready')
        locked('campaign.json',cfg)
        (ROOT/'runs').mkdir()
        names={'native':None,'r11':program}
        rows=ex.batch(cfg,'validation',names)
        summary=ex.report(rows,list(names),'validation')
        summary['by_benchmark']={b:ex.report([r for r in rows if r['domain']==b],list(names),'validation')
                                 for b in ('swegym','appworld')}
        locked('evaluation11-results.json',summary)
        save('progress.json',dict(phase='validation',time=time.time(),active=[],waiting=[],
             status='complete' if not summary['missing'] else 'needs_inspection',report=summary))
        print('DONE',summary,flush=True)

def main(mode):
    check(mode in ('check','start') and ROOT==Path.cwd() and ROOT.name=='delta-evo-r11-20261217'
          and not ex.blocked() and not (ROOT/'runs').exists(),'wrong scope, blocked or started')
    setup()
    transport_g2.install()
    cfg=inherited()
    if mode=='check':
        preflight(cfg)
        return
    receipt=read('preflight11.json')
    check(receipt['source']==code() and receipt['cfg']==digest(cfg),'recheck')
    frozen=design(cfg)
    run(*accept(cfg,frozen))

if __name__=='__main__':
    os.umask(0o077)
    with open('controller11.lock','a') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        try:main(sys.argv[1])
        except Exception:
            save('controller-error11-'+str(time.time_ns())+'.json',dict(detail=traceback.format_exc()))
            raise
