from pathlib import Path as P
import os,subprocess,json,time,sys,fcntl
home=P(__file__).resolve().parent
os.umask(0o077)
with (home/'start.lock').open('a') as f:
    fcntl.flock(f,fcntl.LOCK_EX|fcntl.LOCK_NB)
    for group in sys.argv[1:]:
        d=home.parent/{'repair':'paired-five25-repair-20261218','v2':'v2-fixed-five25-sol-20261218'}[group]/'five'
        assert (home/(group+'.checked.json')).exists() and not (home/(group+'.launched')).exists()
        with (home/(group+'-'+str(time.time_ns())+'.log')).open('xb') as log:
            p=subprocess.Popen([d/'venv/bin/python','-Bu',home/'dispatch.py',group,'start'],cwd=d,stdin=subprocess.DEVNULL,stdout=log,stderr=subprocess.STDOUT,start_new_session=True)
            print(group,p.pid,log.name,flush=True)
