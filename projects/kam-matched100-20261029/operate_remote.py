"""Explicit one-shot campaign operations, no recurring GPT task."""
from pathlib import Path
import collections,json,os,subprocess,sys,time
N=Path('/data/share/lizh639/kam-matched100-20261029');P=N.parent
PY=P/'opencua-baseline-516-20261026/osworld-repair2/.venv/bin/python'
def read(p):return json.loads(p.read_text())
def save(p,x):p.write_text(json.dumps(x,indent=2))
def spawn(command,log):
    env=dict(os.environ,PATH=str(PY.parent)+':'+os.environ.get('PATH',''),CUDA_VISIBLE_DEVICES='',NVIDIA_VISIBLE_DEVICES='void',OPENBLAS_NUM_THREADS='1',OMP_NUM_THREADS='1',SUZ_PRIVATE_IPAM='1',PYTHONPATH=str(P/'private-network-ipam-r7-20261028'))
    with log.open('a') as f:proc=subprocess.Popen(command,cwd=N,env=env,stdout=f,stderr=subprocess.STDOUT,start_new_session=True)
    return dict(pid=proc.pid,start_ticks=int(Path('/proc',str(proc.pid),'stat').read_text().rsplit(')',1)[1].split()[19]),started=time.time(),log=str(log))
mode=sys.argv[1]
if mode=='preflight':
    assert not (N/'preflight-processes.json').exists(),'Preflight already launched; inspect before retry'
    jobs=read(N/'jobs.json');selected={}
    for b in ['osworld','webarena_verified']:
        for i,j in enumerate(jobs):
            if j['benchmark']!=b:continue
            if b=='webarena_verified':
                manifest=read(N/'environments'/b/'task-manifest.json')['tasks'];r=next(r for r in manifest if r['id']==j['task'])
                if read(N/'environments'/b/r['path'])['sites']!=['reddit']:continue
            selected[b]=i;break
    assert len(selected)==2
    receipts={b:dict(job=i,**spawn([str(PY),'-u',str(N/'run_job.py'),'--job',str(i),'--preflight'],N/'preflight-logs'/(b+'.log'))) for b,i in selected.items()}
    save(N/'preflight-processes.json',receipts);print(json.dumps(receipts))
elif mode=='start':
    assert not (N/'dispatch-process.json').exists(),'Already started'
    sys.path.insert(0,str(N));from release_gate import verify
    release=verify()
    for b in ['osworld','webarena_verified']:
        proof=read(N/'gates'/(b+'.json'));assert proof['passed'] and proof['release_sha256']==release['release_sha256']
    assert read(N/'control/concurrency.json')['max_active']==30
    process=spawn([str(PY),'-u',str(N/'dispatch.py')],N/'logs/dispatch.log')
    save(N/'dispatch-process.json',process);print(json.dumps(process))
elif mode=='status':
    for name in ['status.json','preflight-processes.json','dispatch-process.json']:
        if (N/name).exists():print(name,json.dumps(read(N/name)))
    for log in (N/'preflight-logs').glob('*world.log'):print(log.name,log.read_text()[-1800:])
    log=N/'preflight-logs/webarena_verified.log'
    if log.exists():print(log.name,log.read_text()[-1800:])
    log=N/'logs/dispatch.log'
    if log.exists():print(log.name,log.read_text()[-1800:])
