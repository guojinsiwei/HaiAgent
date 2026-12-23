"""Fill three free slots while the first trial runs. One dispatcher owns the remaining tasks."""
from pathlib import Path
import json, os, fcntl, time, subprocess as sp, signal
from concurrent.futures import ThreadPoolExecutor, as_completed
from .launch import META,STUDY,solve
from ..run_job import run_job

def matching(pid,argv):
    p=Path('/proc')/str(pid)
    return p.is_dir() and p.joinpath('cwd').resolve()==Path.cwd() and p.joinpath('cmdline').read_bytes().strip(b'\0').split(b'\0')==[s.encode() for s in argv]

def main(first,waiting):
    os.umask(0o077)
    with open('app_queue.lock','a') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        jobs=[j for j in json.loads((STUDY/'pending.json').read_bytes()) if j['benchmark']=='appworld']
        if len(jobs)!=6 or not all(j['arm']=='parent' and j['round']==0 for j in jobs):
            raise RuntimeError('changed batch')
        if (STUDY/'results'/jobs[0]['id']).exists() or not matching(first,['venv/bin/python','-Bu','-m','delta2_evo.deployment.launch','first']):
            print('first has finished, original queue remains active');return
        if not matching(waiting,['bash','follow-app.sh']):raise RuntimeError('waiter changed')
        children=(Path('/proc')/str(waiting)/'task'/str(waiting)/'children').read_text().split()
        if len(children)!=1 or not matching(children[0],['flock','-w','7600','live.lock','true']):
            raise RuntimeError('waiter is no longer idle')
        # Replace only the idle waiting shell. No in-flight worker receives a signal.
        os.kill(waiting,signal.SIGTERM)
        time.sleep(1)
        if matching(waiting,['bash','follow-app.sh']):raise RuntimeError('waiter still running')
        if any((STUDY/'attempts'/j['id']).exists() for j in jobs[1:]):raise RuntimeError('already active')
        with ThreadPoolExecutor(3) as pool:
            it=iter(jobs[1:])
            live={}
            def submit():
                j=next(it,None)
                if j:
                    print('dispatch',j['task'],flush=True)
                    live[pool.submit(run_job,STUDY,j['id'],solve,**META)]=j
            for _ in range(3):submit()
            while live:
                f=next(as_completed(live))
                print(live.pop(f)['task'],f.result(),flush=True)
                submit()
if __name__=='__main__':
    import sys
    main(*map(int,sys.argv[1:]))
