"""Observe one campaign lifetime; never replay tasks or mask a stopped process."""
import fcntl
import json
import os
from pathlib import Path
import signal
import subprocess
import sys
import time

ROOT=Path(__file__).resolve().parent

def save(name,value):
    path=ROOT/name;temp=path.with_suffix('.supervisor.tmp')
    temp.write_text(json.dumps(value,indent=2));temp.replace(path)

def main():
    with (ROOT/'supervisor.lock').open('a') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        if (ROOT/'USER-STOP').exists():raise RuntimeError('Explicit user stop retained')
        with (ROOT/'learning.lock').open('a') as learning:
            fcntl.flock(learning,fcntl.LOCK_EX|fcntl.LOCK_NB)
        config=json.loads((ROOT/'deployment.json').read_text())
        coordinator=config.get('coordinator','campaign.py')
        if coordinator not in {'campaign.py','matched_learning.py','resume_campaign.py'}:
            raise ValueError('Unsupported coordinator entry point')
        argv=[sys.executable,'-Bu',str(ROOT/coordinator)]
        with (ROOT/'coordinator.log').open('ab') as stream:
            child=subprocess.Popen(argv,cwd=ROOT,stdout=stream,stderr=subprocess.STDOUT,stdin=subprocess.DEVNULL)
            start=(Path('/proc')/str(child.pid)/'stat').read_text().split()[21]
            def stop(signum,frame):
                save('SUPERVISOR-STOP.json',dict(at=time.time(),signal=signum))
                child.send_signal(signum)
            signal.signal(signal.SIGTERM,stop);signal.signal(signal.SIGINT,stop)
            while child.poll() is None:
                save('supervisor-status.json',dict(state='running',at=time.time(),pid=os.getpid(),
                     child_pid=child.pid,child_start=start,argv=argv))
                try:child.wait(timeout=10)
                except subprocess.TimeoutExpired:pass
            code=child.returncode
            save('supervisor-status.json',dict(state='exited',at=time.time(),pid=os.getpid(),
                 child_pid=child.pid,exit_code=code))
            state=json.loads((ROOT/'status.json').read_text())
            if state.get('state') not in {'finished','blocked','training_incomplete','budget_wait','engineering_hold','confirmation_incomplete'}:
                save('status.json',dict(state='coordinator_exited',at=time.time(),exit_code=code,
                     previous_state=state,action='Inspect existing worker and billing records before resuming'))
            return code

if __name__=='__main__':sys.exit(main())
