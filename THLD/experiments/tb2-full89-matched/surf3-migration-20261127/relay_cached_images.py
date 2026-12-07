"""Relay exact historical Docker images over SSH; no credentials copied to servers."""
from pathlib import Path
import json,subprocess,time
R=Path(__file__).resolve().parent
images=['alexgshaw/pytorch-model-recovery:20251031','alexgshaw/schemelike-metacircular-eval:20251031','alexgshaw/git-leak-recovery:20251031']
ssh=['ssh','-T','-o','BatchMode=yes','-o','ConnectTimeout=15','-o','IPQoS=none','-o','ServerAliveInterval=15','-o','ServerAliveCountMax=3']
start=time.time();count=0
with (R/'image-relay-source.log').open('wb') as source_log,(R/'image-relay-target.log').open('wb') as target_log:
    source=subprocess.Popen(ssh+['-i','C:/Users/54177/.ssh/cubestudio_notebook','lizh639@172.16.108.236','docker','save',*images],stdout=subprocess.PIPE,stderr=source_log)
    target=subprocess.Popen(ssh+['surf3-new','docker','load'],stdin=subprocess.PIPE,stdout=target_log,stderr=target_log)
    try:
        while chunk:=source.stdout.read(1024*1024):
            target.stdin.write(chunk);count+=len(chunk)
            if count%(1024*1024*512)<1024*1024:print(json.dumps(dict(transferred_MiB=count//2**20,seconds=round(time.time()-start))),flush=True)
        target.stdin.close();a=source.wait();b=target.wait();assert a==b==0,(a,b)
    finally:
        for p in (source,target):
            if p.poll() is None:p.terminate()
receipt=dict(time=time.time(),images=images,bytes=count,seconds=time.time()-start,source_exit=a,target_exit=b)
(R/'IMAGE-RELAY-RECEIPT.json').write_text(json.dumps(receipt,indent=2));print(json.dumps(receipt))
