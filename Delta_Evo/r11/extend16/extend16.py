"""Frozen Delta vs R11 paired validation. Selection sees historical Delta scores only."""
from collections import Counter,defaultdict
from pathlib import Path
import fcntl,os,sys,tempfile,time,shutil,subprocess,traceback
import train,engine,experiment10 as ex,app_plan,transport_g2,transport11
from engine import ROOT,read,save,digest,check,host,make
from boot10 import setup,route
from design10 import locked,hashfiles

R10=ROOT.parent/'delta-evo-r10-20261217'
R11=ROOT.parent/'delta-evo-r11-20261217'
FIX=ROOT.parent/(R11.name+'-repair1')
BASE='47a91d609d850b0f12e01d6f4989daed4963c878f0a512d3650d0989bb17f716'
PATCH='1f5957a9f6693f284f93c95df6bfa487582f101880a0041d0b0786048a114f18'

def history():
    out={}
    for source in (R10,R11,FIX):
        status=read(source/'progress.json')
        check(not status['active'] and not status['waiting'],'prior workers')
        for d in sorted((source/'runs').iterdir()):
            if not (d/'assignment.json').exists():continue
            c=read(d/'assignment.json')
            if c['phase']!='validation' or c['label']!='native':continue
            z=read(d/'outcome.json')
            if z['status']!='scored':continue
            a=d/'parent/audit'
            j=read(a.parent/'job.json')
            grade=read(a/'official.json')
            wire=read(a/'pair-transport.json')
            pin=read(a/'pair-identity.json')
            task=j['task']
            check(task not in out and task==z['task']==c['row']['id']==grade['id']
                and j['split']=='validation' and j['source']==pin['source']==ex.NATIVE
                and j['policy']=={'workflow':None} and j['policyId']==pin['policyId']
                and j['experiment']==c['experiment']==z['experiment']==pin['experiment']
                and wire['ok'] and not wire['unsettled'] and z['score']==grade['score'] in (0,1)
                and all(v['returned']=='gpt-6.2-sol' for v in wire['versions']),'historical baseline')
            out[task]=dict(group=j['group'],score=z['score'],source=source.name,job=c['job'])
    check(len(out)==16,'incomplete historical Native results')
    return out

def select_tasks():
    inventory=read(R11/'inventory11.json')
    check(digest(inventory)==read(R11/'design11.json')['inventory'] and
          len(inventory['rows'])==513,'training inventory drift')
    groups={r['group'] for r in inventory['rows']}
    seen={r['task'] for r in inventory['rows']}
    previous={c['row']['id'] for c in read(R11/'validation-cases.json')}
    check(previous==set(inventory['holdout']) and len(previous)==8,'R11 tasks')
    prior=history()
    stats=defaultdict(list)
    for r in prior.values():stats[r['group']].append(r['score'])
    rates={g:dict(passed=sum(v),scored=len(v)) for g,v in stats.items()}
    medium={g for g,v in stats.items() if len(v)>=2 and .30<=sum(v)/len(v)<=.70}
    pool=[r for r in train.available(train.pool()) if r['split']=='validation' and
          r['group'] not in groups and r['id'] not in seen|previous]
    gym=[r for r in pool if r['group'] in medium and r['benchmark']=='swegym']
    check(len(gym)==11 and len({r['group'] for r in gym})==2,'changed candidate inventory')
    # Include the three unused validation scenarios' variants in the full manifest.
    # The other two are from distinct families that have no exact native trial on these IDs.
    manifest=read('all.json')['tasks']
    index={r['id']:r for r in manifest}
    fresh=['3c13f5a_3','d0b1f43_1','229360a_2']
    apps=[dict(index['appworld:'+key],image_id=app_plan.IMAGE) for key in
          fresh+['34d9492_1','82e2fac_1']]
    check(len({r['group'] for r in apps})==5 and all(r['id'] not in prior for r in apps),'AppWorld overlap')
    check(not {r['id'] for r in apps[:3]}&{r['id'] for r in pool},'reserve mismatch')
    # Alternate repositories. Insert AppWorld before the subsequent worker waves.
    buckets=defaultdict(list)
    for r in gym:buckets[r['group']].append(r)
    for q in buckets.values():q.sort(key=lambda x:(x['id'] in prior,digest(x['id'])))
    rows=[]
    while any(buckets.values()):
        for g in sorted(buckets):
            if buckets[g]:rows.append(buckets[g].pop(0))
    for position,r in zip([1,4,7,10,13],apps,strict=True):rows.insert(position,r)
    keys={r['id'] for r in rows}
    check(len(keys)==len(rows)==16 and not keys&(seen|previous) and
          all(r['split']=='validation' and r['group'] not in groups and
              all(r[k]==v for k,v in index[r['id']].items()) for r in rows),'leakage or identity')
    return rows,dict(selection='Native group success, 0.30-0.70 inclusive. Five separate AppWorld families.',
          historical_native=prior,by_group=rates,medium_groups=sorted(medium),
          inventory=digest(inventory),train_groups=len(groups),training_overlap=0,prior_R11_overlap=0,
          prior_native_validation_overlap=sorted(keys&set(prior)),additional_appworld_variants=fresh,
          selected=[r['id'] for r in rows])

def build():
    check(ROOT==Path.cwd() and ROOT.name=='delta-evo-r11-16-20261217' and not ex.blocked(),'scope')
    base=read(R11/'campaign.json')
    fix=read(FIX/'campaign.json')
    frozen=read('evolved11.json')
    check(digest(base)==BASE and digest(fix)==PATCH and ex.signature()==base['source']==fix['source']
          and digest(frozen)==base['evolution']==fix['evolution'] and
          base['baseline']==ex.NATIVE and base['candidate']==engine.SOURCE,'release drift')
    program,=frozen['candidates']
    check(ex.fingerprint(program)==frozen['behavior'],'workflow drift')
    paths='transport10.py relay_alias10.mjs test_recovery10.mjs transport_g2.py alias_g2.mjs test_g2.mjs transport11.py test_wire11.mjs'.split()
    files=[ROOT/'ops'/n for n in paths]
    check(all(p.read_bytes()==(FIX/'ops'/p.name).read_bytes() for p in files),'transport drift')
    rows,meta=select_tasks()
    cfg=dict(base,name=ROOT.name,plan=dict(validation=rows),max_jobs=32,selection=digest(meta),
             entry=hashfiles([*files,Path(__file__).resolve()]),baseline_campaign=BASE,transport_campaign=PATCH)
    arms={'native':None,'r11':program}
    jobs=ex.cases(cfg,'validation',arms)
    check(len(jobs)==32 and len({c['experiment'] for c in jobs})==32
          and Counter(c['label'] for c in jobs)=={'native':16,'r11':16},'pair count')
    return cfg,arms,jobs,meta

def install():
    setup()
    transport_g2.install()
    prepare=engine.prepare_files
    def overlay(job,tmp):
        mounts=prepare(job,tmp)
        transport11.adapt(tmp)
        return mounts
    engine.prepare_files=overlay

def validate(cfg,jobs):
    data=engine.launch.META['app_data']
    check(host.image_id(engine.launch.META['app_image'])==app_plan.IMAGE,'AppWorld image')
    held={k.rsplit('_',1)[0] for name in ('dev','test_normal','test_challenge')
          for k in app_plan.members(data,name)}
    for r in cfg['plan']['validation']:
        check(host.image_id(r['image_id'])==r['image_id'],'missing image '+r['id'])
        if r['benchmark']=='appworld':
            key=r['task']
            check(key.rsplit('_',1)[0] not in held and key in app_plan.members(data,'train') and
                  (data/'tasks'/key/'ground_truth/evaluation.py').is_file(),'data split')
            with tempfile.TemporaryDirectory(dir=ROOT) as tmp:
                check(bool(host.public_world(data,key,Path(tmp)/'public')),'bad AppWorld public assets')
    for i,c in enumerate(jobs):
        j=make(c['row'],'parent',c['experiment'],c['policy'])
        check(j['source']==(ex.NATIVE if c['label']=='native' else engine.SOURCE) and
              not any(j['prefix_'+k] for k in ('requests','spent','seconds','tokens')),'job binding')
        with tempfile.TemporaryDirectory(dir=ROOT) as tmp:
            d=Path(tmp)
            engine.prepare_files(j,d)
            check(read(d/'policy.json')==c['policy'],'worker policy')
            if i==0:
                for test in ('test_recovery10.mjs','test_g2.mjs','test_wire11.mjs'):
                    shutil.copyfile(ROOT/'ops'/test,d/test)
                    subprocess.run(['node',test],cwd=d,check=True,timeout=45)
    subprocess.run(['node','--test','workflow10.test.mjs'],check=True,timeout=60,
                   env=dict(os.environ,CANDIDATES='evolved11.json'))
    return route()

def main(mode):
    check(mode in ('check','start') and not any((ROOT/k).exists() for k in
          ['campaign.json','runs','progress.json','validation-cases.json']),'already launched or unknown mode')
    cfg,arms,jobs,meta=build()
    install()
    verify=dict(config=digest(cfg),cases=digest(jobs),selection=digest(meta))
    if mode=='check':
        proof=validate(cfg,jobs)
        locked('selection16.json',meta)
        save('preflight16.json',dict(pin=verify,route=proof))
        print('VERIFIED',verify,proof,flush=True)
        return
    check(read('preflight16.json')['pin']==verify and read('selection16.json')==meta,'post-check drift')
    proof=route()
    check(not ex.blocked() and cfg['source']==ex.signature(),'changed before start')
    locked('campaign.json',cfg)
    locked('started16.json',dict(time=time.time(),pid=os.getpid(),pin=verify,route=proof))
    (ROOT/'runs').mkdir()
    rows=ex.batch(cfg,'validation',arms)
    scores=ex.report(rows,list(arms),'validation')
    scores['by_benchmark']={b:ex.report([r for r in rows if r['domain']==b],list(arms),'validation')
                            for b in ('appworld','swegym')}
    paired=[r for r in rows if all(r['cases'][k]['status']=='scored' for k in arms)]
    for key,subset in [('paired',paired),('both_pass',[r for r in paired if all(r['cases'][k]['score']==1 for k in arms)])]:
        scores[key+'_tokens']=dict(tasks=len(subset),**{k:sum(read(ROOT/'runs'/r['cases'][k]['job']/
             'parent/result.json')['tokens'] for r in subset) for k in arms})
    locked('evaluation16-results.json',scores)
    save('progress.json',dict(phase='validation',time=time.time(),active=[],waiting=[],finished=len(jobs),
         status='needs_inspection' if scores['missing'] else 'complete',report=scores))
    print('DONE',scores,flush=True)

if __name__=='__main__':
    os.umask(0o077)
    with open('controller16.lock','a') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        try:main(sys.argv[1])
        except Exception:
            save('error16-'+str(time.time_ns())+'.json',dict(detail=traceback.format_exc()))
            raise
