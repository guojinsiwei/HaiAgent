"""One clean retry of the interrupted validation, with a separate run tree."""
import os,time,sys,traceback,subprocess
from unittest.mock import patch
import budget81,run8,launch_g2,validate81 as ctl,stream81
from openings81 import (audit,exclusive,setup,sources,OUT,HERE,ROOT,check,read,
                        digest,save,freeze,key,verified,sha)

NAME='validation81-retry1'

def before():
    old=audit()
    pre=read(OUT/'preflight.json')
    check(pre['sources']==sources() and pre['old']==digest(old),'preflight inputs')
    plan=read('plan-g2.json')
    jobs,assignment=ctl.schedule(plan,read('completed-g3.json'),read('completed-r8-g3.json'))
    check(jobs==read('validation81-cases.json')['cases'] and len(jobs)==16
          and assignment==read('validation81-lock.json')['assignment'],'changed cohort')
    for c in jobs:
        receipt=read(ROOT/'preflight'/key(c)/'result.json')
        pin=pre['verified'][key(c)]
        check(verified(c) and pin['receipt']==digest(receipt) and pin['prefix']==c['prefix']['state_sha'],
              'preflight mismatch')
    spec=dict(name=NAME,source=sha(HERE/'retry81.py'),original=old['old_tag'],old=digest(old),
              manifest=digest(jobs),offline=digest(pre),tests={n:sha(HERE/n) for n in
              ('test_stream81.py','test_incident81.py')})
    return jobs,assignment,spec

def run(mode):
    check(mode in ('check','start'),'unknown operation')
    with exclusive():
        jobs,assignment,spec=before()
        if mode=='check':
            for test in spec['tests']:
                subprocess.run([sys.executable,'-B',str(HERE/test)],check=True,timeout=80)
            check(before()[2]==spec,'changed during verification')
            save(OUT/'checks.json',spec)
            print('PASS',digest(spec))
            return
        check(read(OUT/'checks.json')==spec,'verify the overlay first')
        check(not (OUT/'started.json').exists(),'already started')
        for file in ('progress.json','finish-error.json','final-progress.json','HOLD'):
            freeze(OUT/('previous-'+file),read(file))
        check('ValueError: held' in read('finish-error.json')['error'],'controller state')
        check(audit()==read(OUT/'prior.json'),'old ledger drift')
        # Only this root's automatic circuit breaker is archived. The older
        # training root retains the hard-linked handoff HOLD.
        archive=OUT/'automatic-stop.json'
        check(not archive.exists(),'previous handoff')
        (ROOT/'HOLD').rename(archive)
        try:
            check(read(archive)==read(OUT/'previous-HOLD'),'unexpected hold')
            check(ctl.protocol()==read('finish-protocol.json'),'protocol drift')
            cfg=read('campaign.json')
            check(not run8.held() and not (ctl.plan8.BASE/'HOLD').exists(),'other stop')
            setup()
            budget81.install()
            proof=ctl.route()
            save(OUT/'ingress.json',proof)
            check(not any((ROOT/k).exists() for k in ('STOP','USER-STOP','HOLD')),'operator stop')
            os.rename(ROOT/'finish-error.json',OUT/'prior-failure.json')
            (OUT/'runs').mkdir()
            tag=digest([cfg,NAME,jobs])
            check(tag!=spec['original'],'old experiment id')
            freeze(OUT/'started.json',dict(spec=spec,tag=tag,start=time.time(),cases=len(jobs)))
        except Exception:
            if not (ROOT/'HOLD').exists():os.link(archive,ROOT/'HOLD')
            raise
        try:
            ctl.state('validating',pairs=24,assigned=8,jobs=len(jobs),guard_rules=0,
                      folder=str(OUT),experiment=tag)
            prior_held=run8.held
            def stopped():
                return prior_held() or any((d/k).exists() for d in (ROOT,OUT)
                        for k in ('STOP','USER-STOP','HOLD'))
            # Frozen manifests live in ROOT. Only new attempt paths point at OUT.
            with patch.object(launch_g2,'ROOT',OUT),patch.object(run8,'ROOT',OUT),\
                 patch.object(run8,'held',stopped),patch.object(ctl,'ROOT',OUT):
                runs=run8.batch(NAME,jobs,cfg)
                check(read(NAME+'-cases.json')['tag']==tag,'retry experiment drift')
                a=ctl.results(jobs,assignment,tag,'learned')
                b=ctl.results(jobs,assignment,tag,'r8')
            ctl.state('finished' if a['matched']==b['matched']==8 else 'needs_inspection',
                      pairs=24,assigned=8,matched=a['matched'],r8_matched=b['matched'],
                      experiment=tag,folder=str(OUT),guard_rules=0,recommendation=a['recommendation'],
                      extra_physical_tokens=sum(r.get('physical',0) for r in runs))
        except Exception:
            save('finish-error.json',dict(time=time.time(),error=traceback.format_exc()))
            ctl.state('needs_inspection',folder=str(OUT),pairs=24,experiment=tag)
            raise

if __name__=='__main__':run(sys.argv[1])
