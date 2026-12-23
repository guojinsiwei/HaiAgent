"""Hand unused R1 slots to R2 without terminating any in-flight solver."""
import json,os,time,fcntl,subprocess as sp
from pathlib import Path
from engine import ROOT,save,read,digest,check

OLD=ROOT.parent/'delta-r52-train-20261215-r1'
OLD_ID='3d0adcbe3fff430c9a8b6e9ecf2441443bd39c5428f7f596e44eed70348a5c69'
def drain():
    check(ROOT.name=='delta-r52-train-20261215-r2' and Path.cwd()==ROOT,'root')
    check(digest(read(OLD/'campaign.json'))==OLD_ID,'campaign')
    with (ROOT/'transition.lock').open('a') as lock:
        fcntl.flock(lock,fcntl.LOCK_NB|fcntl.LOCK_EX)
        while not (ROOT/'HOLD').exists():
            p=sorted((OLD/'runs').glob('*/batch.json'))[-1]
            b=read(p)
            check(b['experiment']==OLD_ID and b['phase']=='train','wrong batch')
            todo=[p.parent/digest(r['id'])[:16] for r in b['rows']]
            pending=[r['id'] for r,d in zip(b['rows'],todo) if
                     not ((d/'outcome.json').exists() or (d/'child/audit/pair-identity.json').exists())]
            if pending and pending!=['swegym:python__mypy-14569']:
                time.sleep(2)
                continue
            if (p.parent/'done.json').exists():
                if read(OLD/'progress.json')['status'] in ('held','needs_inspection'):break
                time.sleep(1)
                continue
            # This flag stops the next batch. It never interrupts a running solver.
            with (OLD/'HOLD').open('x') as f:f.write('R2 handover. Finish all current branches, do not dispatch another R1 batch.\n')
            print('R1_DRAINING',p.parent.name,pending,flush=True)
            break
        if (ROOT/'HOLD').exists():return
        check((OLD/'HOLD').exists(),'missing old hold')
        save(ROOT/'handover.json',dict(experiment=OLD_ID,batch=b['index'],time=time.time()))
        # Reuse the frozen image registry and let any old pulls finish first.
        with (OLD/'gym_plan.lock').open('a') as gym:
            fcntl.flock(gym,fcntl.LOCK_EX)
            check(read(OLD/'gym_plan.json')==read(ROOT/'gym_plan.json'),'gym plan')
            for file in ['gym_ready.json','gym_prepare.json']:
                save(ROOT/file,read(OLD/file))
            if (ROOT/'HOLD').exists():return
            with (ROOT/'gym_prepare.log').open('ab') as log:
                proc=sp.Popen([str(ROOT/'venv/bin/python'),'-u','-B','gym_plan.py','prepare','--workers','2'],
                    stdin=sp.DEVNULL,stdout=log,stderr=sp.STDOUT,start_new_session=True)
                (ROOT/'gym_prepare.pid').write_text(str(proc.pid))
            print('R2_GYM',proc.pid,flush=True)

if __name__=='__main__':
    os.umask(0o077)
    drain()
