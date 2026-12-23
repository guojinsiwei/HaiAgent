"""Offline checks and ownership for the validation retry, while the automatic HOLD remains."""
from pathlib import Path
from concurrent.futures import ProcessPoolExecutor
import contextlib,fcntl,multiprocessing,os,sys
import stream81,incident81,engine,run61,train,resume81
from engine import ROOT,check,read,digest,save,lines
from run61 import freeze,verified,key
from budget81 import sha

HERE=Path(__file__).resolve().parent
OUT=ROOT/'validation-retry1'

@contextlib.contextmanager
def exclusive():
    os.umask(0o077)
    with open('finish.lock','a') as f,open('controller.lock','a') as c:
        for lock in (f,c):fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        yield

def sources():
    return {n:sha(HERE/n) for n in ('stream81.py','openings81.py','incident81.py',
                    'resume81.py','glob81.mjs','validate81.py','combine81.py')}

def audit():
    cfg=read('campaign.json')
    check(digest(cfg)=='19f590999dad2c9cb13e793f838f763e7a4df560cecd7f27aaa9f57f2445ba65'
          and cfg['inputs']==digest(train.inputs()) and cfg['signature']==run61.signature()
          and all(cfg[k]==v for k,v in run61.LIMITS.items()),'campaign drift')
    old=incident81.inspect_old(ROOT)
    for k,r in old['failed'].items():
        a=ROOT/'runs'/k/'child/audit'
        lease=r['unresolved_lease']
        events=[v for v in lines(a/'host-ledger.jsonl') if v.get('lease')==lease]
        check(events[0]['event']=='reserved' and events[-1]['event']=='reconciliation_required'
            and events[-1]['usage'] is None and not any(e['event']=='settled' for e in events),'old host ledger')
        r['host_request_id']=next((v.get('request_id') for v in events if v['event']=='headers'),None)
        r['host_error']=next((v.get('kind') for v in events if v['event']=='error'),None)
        r['wait_s']=next(v['wait_s'] for v in lines(a/'admission.jsonl') if v['lease']==lease)
    check(read('validation-opening81.json')==read('glob81-lock.json')==
          resume81.binding(resume81.record()),'glob protocol drift')
    check(not (OUT/'runs').exists(),'already launched')
    return old

def setup():
    engine.setup()
    stream81.install()

def check_one(c):
    # The frozen preflight helper creates a fresh, network-free container.
    d=ROOT/'preflight'/key(c)
    result=run61.test_case(c)
    rec=read(d/'result.json')
    check(result[1] and verified(c),str(result))
    a=Path(rec['folder'])/'audit'
    proof=read(a/'prefix-proof.json')
    identity=read(a/'pair-identity.json')
    check(proof['verified'] and proof['state_sha256']==c['prefix']['state_sha']
          and proof['prefix_sha256']==c['prefix']['sha'] and rec['paid']==0,'bad opening')
    return key(c),dict(receipt=digest(rec),guard=identity['guard'],transport=identity['transport'],
                       prefix=proof['state_sha256'])

def main():
    with exclusive():
        old=audit()
        OUT.mkdir(exist_ok=True)
        freeze(OUT/'prior.json',old)
        jobs=read('validation81-cases.json')['cases']
        if not (OUT/'previous-preflight.json').exists():
            freeze(OUT/'previous-preflight.json',{key(c):read(ROOT/'preflight'/key(c)/'result.json') for c in jobs})
        start=sources()
        ordered=sorted(jobs,key=lambda c:c['task']!=resume81.TASK)
        checked={}
        with ProcessPoolExecutor(4,initializer=setup,mp_context=multiprocessing.get_context('spawn')) as pool:
            for k,rec in pool.map(check_one,ordered):
                checked[k]=rec
                print('OFFLINE OK',k,flush=True)
        check(len(checked)==16 and start==sources() and audit()==old,'changed during offline')
        save(OUT/'preflight.json',dict(sources=start,verified=checked,old=digest(old)))
        print('VERIFIED 16/16',flush=True)

if __name__=='__main__':main()
