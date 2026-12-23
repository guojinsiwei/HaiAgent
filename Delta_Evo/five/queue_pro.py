"""Wait only on this batch's six independently graded Pro pairs, never issue a model call."""
from pathlib import Path
import os,time,subprocess,sys,fcntl,json
from five import ROOT,read,save,check,sha

def run():
    check(ROOT==Path('/mnt/data3/surf3/delta-five-20261217/core') and Path.cwd()==ROOT,'scope')
    swe=ROOT.parent/'swe'
    tasks=read(swe/'pro-files.json')
    check(len(tasks)==6,'sample size')
    expected=sha(swe/'pro-files.json')
    end=time.monotonic()+7200
    old=-1
    while time.monotonic()<end:
        if any(Path(x).exists() for x in ('STOP','USER-STOP','plans/swepro.ready')):return
        check(sha(swe/'pro-files.json')==expected,'tasks changed')
        ready=sum(any(swe.glob('pro-v2-check*/'+t+'/verified.json')) for t in tasks)
        if ready!=old:
            print('VERIFIED',ready,'of',len(tasks),time.time(),flush=True)
            old=ready
        if ready==6:
            subprocess.run([sys.executable,'-B',str(swe/'verified_swe.py'),'swepro'],timeout=180,check=True)
            subprocess.run([sys.executable,'-B','-u','../handover.py','swepro'],timeout=950,check=True)
            return
        time.sleep(12)
    raise TimeoutError('SWE-Pro controls incomplete')
if __name__=='__main__':
    os.umask(0o077)
    with open('logs/pro-watch.lock','a') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        run()
