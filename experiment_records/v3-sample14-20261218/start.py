from pathlib import Path
import sys,os,time,subprocess,fcntl,json
H=Path(__file__).resolve().parent
os.umask(0o077)
with (H/'start.lock').open('a') as f:
    fcntl.flock(f,fcntl.LOCK_EX|fcntl.LOCK_NB)
    for lane in sys.argv[1:]:
        assert lane in ['five','gym']
        d=H/lane
        assert (d/'checked.json').is_file() and not (d/'launched').exists() and not list((d/'runs').iterdir())
        with (d/'logs'/('start-'+str(time.time_ns())+'.log')).open('xb') as log:
            p=subprocess.Popen([d/'venv/bin/python','-Bu','../lane.py','start'],cwd=d,stdin=subprocess.DEVNULL,stdout=log,stderr=subprocess.STDOUT,start_new_session=True)
            print(lane,p.pid,log.name,flush=True)
            (d/'start-pid.json').write_text(json.dumps(dict(pid=p.pid,log=log.name,time=time.time())))
