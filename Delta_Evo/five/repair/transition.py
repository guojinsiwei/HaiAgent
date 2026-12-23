"""Reserve the next jobs without sending any signal to in-flight solvers."""
import os,time,fcntl
from stage_bridge import OLD,NEW,BASE,PLAN,integrity
from engine import read,save,check,ROOT,digest
import five

FLAG=OLD/'HOLD'
STAMP=NEW/'legacy-drain.json'

def owned():
    marker=read(STAMP)
    return (FLAG.is_file() and not FLAG.is_symlink() and read(FLAG)==marker and
            marker['handoff']==str(NEW) and marker['pin']==digest(PLAN))

def remaining():
    check(owned(),'previous lane marker changed')
    marker=read(STAMP)
    p=read(OLD/'progress.json')
    check(set(p['active'])<=set(marker['legacy']) and p['pid']==marker['pid'],'unexpected old launch')
    return [k for k in p['active'] if not (OLD/'runs'/k/'outcome.json').exists()]

def begin():
    os.umask(0o077)
    check(ROOT==OLD and NEW.is_dir(),'directory')
    five.gate.MODEL=five.MODEL
    integrity()
    check(read(NEW/'campaign.json')==read('campaign.json') and (NEW/'bridge.json').is_file(),'target')
    check(not any((base/flag).exists() for base in (OLD,NEW) for flag in ('USER-STOP','STOP','HOLD'))
          and not STAMP.exists(),'previous marker')
    # The original runner checks HOLD before worker entry. Switch only when
    # all current workers have already crossed that boundary, and wait for a
    # fresh controller tick to catch jobs that just finished or were admitted.
    for _ in range(40):
        p=read('progress.json')
        if p['status']!='running' or time.time()-p['time']>45:raise RuntimeError('stale controller')
        if len(p['active'])==8 and all((OLD/'runs'/k/'parent/audit/provider-events.jsonl').is_file()
                                     and not (OLD/'runs'/k/'outcome.json').exists() for k in p['active']):
            break
        time.sleep(2)
    else:raise RuntimeError('active wave not settled')
    check(not any((OLD/k).exists() for k in ('USER-STOP','STOP','HOLD')),'human stop')
    obj=dict(handoff=str(NEW),pid=p['pid'],legacy=p['active'],pin=digest(PLAN),time=time.time())
    save(STAMP,obj)
    os.link(STAMP,FLAG)
    time.sleep(7)
    now=read('progress.json')
    check(now['time']>obj['time'] and owned(),'controller did not acknowledge drain')
    print('legacy-drain',remaining(),flush=True)
if __name__=='__main__':
    with (BASE/'repair/transition.lock').open('a') as f:
        fcntl.flock(f,fcntl.LOCK_EX|fcntl.LOCK_NB)
        begin()
