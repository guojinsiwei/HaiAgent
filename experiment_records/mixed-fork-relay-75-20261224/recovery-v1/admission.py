"""Reserve only yet-unstarted slots for the next dispatcher. Never signal a worker."""
import os,sys,time,signal,fcntl
from pathlib import Path
from driver import R,B,PLAN,read,save,require,g,now,verify,log
from current import process
S=R/'transfer'
def reserve():
    jobs,_=verify()
    require(not S.exists() and not g.held() and process(R/'pid','driver.py')
       and not (R/'end.json').exists() and not (R/'handoff').exists(),'not active or already reserved')
    require(process(R/'handoff.pid','settled.py'),'waiting companion changed')
    require((B/'runs').resolve()==B/'runs','runs scope')
    # The only process we retire is the waiting (no-worker) helper we launched in this recovery.
    pid=int((R/'handoff.pid').read_text())
    base=Path('/proc',str(pid))
    require((base/'cmdline').read_bytes().split(b'\0')[-3:-1]==[b'recovery-v1/settled.py',b'handoff']
      and read(R/'plan.json')['pid']!=pid and len(list((base/'task').iterdir()))==1,'helper mismatch')
    todo=[j for p,j in jobs if not (B/'runs'/j['id']).exists()]
    require(len(todo)>3 and all(j['id'] not in read(R/'interrupted-original.json')['failed'] for j in todo),'initial work changed')
    S.mkdir()
    save(S/'intent.json',dict(plan=PLAN,dispatch=read(R/'plan.json')['pid'],at=now(),
         why='cooldown after rejected thinking and explicit 400; in-flight retained',waiting_helper=pid,
         unstarted=[j['id'] for j in todo]))
    # Leave the front slot with the old driver. All later slots have never had a job or request.
    for j in reversed(todo[1:]):
        if g.held():break
        d=B/'runs'/j['id']
        try:d.mkdir(exist_ok=False)
        except FileExistsError:continue
        mark=dict(phase='reserved_not_started',at=now(),plan=PLAN,id=j['id'])
        save(d/'reserved.json',mark)
        log(S/'reserved.jsonl',mark)
    require(not (R/'end.json').exists() and not (R/'handoff').exists() and process(R/'handoff.pid','settled.py')
      and (base/'cmdline').read_bytes().split(b'\0')[-3:-1]==[b'recovery-v1/settled.py',b'handoff'],'helper no longer waiting')
    os.kill(pid,signal.SIGTERM)
    print('reserved for transfer',sum((B/'runs'/j['id']/'reserved.json').is_file() for j in todo),'retired waiting helper',pid)
if __name__=='__main__':
    os.umask(0o077)
    with (R/'admission.lock').open('a') as f:
        fcntl.flock(f,fcntl.LOCK_EX|fcntl.LOCK_NB)
        reserve()
