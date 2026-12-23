"""Overlap the two registered R6 pilot jobs with the last R5.2 validation wave."""
import os, time, sys, fcntl, traceback, hashlib
from pathlib import Path
import run_r6 as r
from engine import ROOT,check,digest,read,save,gate
from history_r6 import ORIGIN,ID

import engine
from admission import Admission
def physical_reserve():
    before=read(ORIGIN/'progress.json')
    check(before['experiment']==ID and not before['old'],'different campaign')
    if before['status']=='complete' and not before['active']:return 0
    if (before['status']!='running' or time.time()-before['time']>90 or before['issued']!=93 or
        not (ORIGIN/'frozen.json').exists()):return 4
    # Every original job has already been issued. Each remaining job can have
    # at most one model request. Child transport is published after socket closure.
    pending=0
    for root in validation:
        if not (root/'outcome.json').exists() and not (root/'child/audit/pair-transport.json').exists():pending+=1
    return min(4,pending)
def worker_reserve():
    # Hold two out of four R6 worker positions on top of the original API limit.
    return min(2,physical_reserve())
def admission(count,unused):
    check(count==4,'physical concurrency')
    return Admission(4,physical_reserve)
original_invoke=engine.invoke
def prepare_early(*args,**kwargs):
    # Only start the metered DSH timeout when there is capacity.
    print('ENV_READY',args[0]['task'],flush=True)
    while physical_reserve()==4:
        check(not (ROOT/'HOLD').exists() and not (ORIGIN/'HOLD').exists(),'hold')
        time.sleep(2)
    return original_invoke(*args,**kwargs)
validation=[]
def init():
    check(read(ORIGIN/'frozen.json')['experiment']==ID,'not frozen')
    for p in sorted((ORIGIN/'runs').glob('*/batch.json')):
        b=read(p)
        if b['phase']!='validation':continue
        check(b['experiment']==ID and len(b['rows'])==1,'batch')
        validation.append(p.parent/digest(b['rows'][0]['id'])[:16])
    check(len(set(validation))==len(validation)==30 and sum(not (p/'outcome.json').exists() for p in validation)<=6,'validation count')
    for n in range(7):
        for newly_admitted in range(4-min(4,n)+1):
            check(min(n,4)+newly_admitted<=4,'combined cap')
    print('Verified 30 issued validation tasks; model slots reserved',physical_reserve(),flush=True)
def start():
    os.umask(0o077)
    check(ROOT==Path.cwd() and not (ROOT/'HOLD').exists() and not (ORIGIN/'HOLD').exists(),'holds')
    expected=digest(read('campaign.json'))
    check(expected=='729174ebfa480f1658fa1f20bea5cb5bf7c85cf6097cb5f6deab24413004c1e6','campaign')
    check(digest(r.train.inputs())==read('campaign.json')['inputs'],'source')
    init()
    if '--test' in sys.argv:return
    route=gate.verify()
    check(not route['fallback'] and route['peer']==gate.PEER,'route')
    old=read('r6.pid')
    pid=Path('/proc')/str(old)
    p=read('progress.json')
    if p['active'] or any((ROOT/'runs').iterdir()):
        print('Original scheduler has begun. No handover.');return
    check(p['status']=='waiting_for_R52_capacity' and p['experiment']==expected and time.time()-p['time']<40,'idle R6')
    check((pid/'cwd').resolve()==ROOT and (pid/'cmdline').read_bytes().split(b'\0')[-3:-1]==[b'run_r6.py',b'start'],'owner')
    check(worker_reserve()<=2 and not (ORIGIN/'HOLD').exists(),'validation tail')
    folder=ROOT/'operations'
    save(folder/'before.json',p)
    save(folder/'overlap.json',dict(time=time.time(),sha256=hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),prior_pid=old,experiment=expected,peer=route,combined_peak=4,r6_while_busy=2))
    flag=ROOT/'HOLD'
    msg='R6 idle controller handover '+str(os.getpid())
    with flag.open('x') as writer:writer.write(msg)
    with open('r6.lock','a') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX)
        check(flag.read_text()==msg,'hold ownership')
        flag.rename(folder/'handover-hold.txt')
        check(not any((ROOT/'runs').iterdir()) and not (ORIGIN/'HOLD').exists(),'unexpected dispatch')
        save('r6.pid',os.getpid())
        r.reservation=worker_reserve
        r.Admission=admission
        engine.invoke=prepare_early
        print('R6_OVERLAP',time.time(),old,os.getpid(),route['peer'],physical_reserve(),flush=True)
        try:r.main(True)
        except Exception:
            save('interruption.json',dict(time=time.time(),reason=traceback.format_exc()[-1200:]))
            raise
if __name__=='__main__':start()
