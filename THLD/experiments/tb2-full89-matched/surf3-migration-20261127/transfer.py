"""Relay SSH streams without copying credentials onto either server."""
from pathlib import Path
import base64,json,subprocess,sys,time
R=Path(__file__).resolve().parent
DEST='/mnt/data3/surf3/thld-tb2-full89-20261127'
SSH=['ssh','-T','-o','ConnectTimeout=15','-o','IPQoS=none','-o','ServerAliveInterval=15','-o','ServerAliveCountMax=3','-o','BatchMode=yes']
mode=sys.argv[1]
code=base64.b64encode((R/'export_source.py').read_bytes()).decode()
command='python3 -c "import base64;exec(base64.b64decode(\''+code+'\'))" '+mode
start=time.time();count=0
with (R/(mode+'-source.log')).open('wb') as sl,(R/(mode+'-target.log')).open('wb') as dl:
    src=subprocess.Popen(SSH+['-i','C:/Users/54177/.ssh/cubestudio_notebook','lizh639@172.16.108.236',command],stdout=subprocess.PIPE,stderr=sl)
    dst=subprocess.Popen(SSH+['surf3-new','umask 077; tar -xzf - -C '+DEST],stdin=subprocess.PIPE,stdout=dl,stderr=dl)
    last=time.time()
    try:
        while chunk:=src.stdout.read(1024*1024):
            dst.stdin.write(chunk);count+=len(chunk)
            if time.time()-last>20:
                print(json.dumps(dict(mode=mode,transferred_MiB=round(count/2**20),seconds=round(time.time()-start))),flush=True);last=time.time()
        dst.stdin.close();a=src.wait();b=dst.wait()
        assert a==b==0,(a,b)
    finally:
        for p in [src,dst]:
            if p.poll() is None:p.terminate()
    receipt=dict(mode=mode,compressed_bytes=count,seconds=time.time()-start,source_exit=a,target_exit=b)
    (R/(mode+'-TRANSFER.json')).write_text(json.dumps(receipt,indent=2));print(json.dumps(receipt),flush=True)
