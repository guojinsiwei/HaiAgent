from pathlib import Path as P
import subprocess,os,time,fcntl,sys,json
root=P(__file__).resolve().parent
os.umask(0o077)
with (root/'launch.lock').open('a') as f:
    fcntl.flock(f,fcntl.LOCK_EX|fcntl.LOCK_NB)
    for n in sys.argv[1:]:
        d=root/n/'five'
        assert n in ('delta','v2') and len(json.loads((d/'checked.json').read_bytes())['jobs'])=={'delta':2,'v2':4}[n]
        assert not (d/'launched').exists() and not list((d/'runs').iterdir())
        log=root/(n+'-'+str(time.time_ns())+'.log')
        with log.open('xb') as out:
            p=subprocess.Popen([d/'venv/bin/python','-Bu',root/'run.py',n,'start'],cwd=root,stdin=subprocess.DEVNULL,stdout=out,stderr=subprocess.STDOUT,start_new_session=True)
        print(n,p.pid,log.name)
        time.sleep(2)
