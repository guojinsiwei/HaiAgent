from pathlib import Path
import json,os,signal,subprocess,sys,time
N=Path('/data/share/lizh639/kam-yz-engineering-rerun-20261029');P=N.parent
sys.path.insert(0,str(N));from dispatch import read,save,live,identity,allowance
from release_gate import verify
receipt=N/'history/historical-retries-added.json';assert not receipt.exists()
release=verify();jobs=read(N/'jobs.json');old=read(N/'dispatch-process.json');assert live(old)
state=read(N/'queue-state.json');routes=[]
for i in [8,50,65,68]:
    assert str(i) not in state['rows'];j=jobs[i]
    out=P/'kam-matched100-20261029/environments'/j['benchmark']/'runs/suz'/j['task'];r=read(out/'result.json')
    assert isinstance(r.get('official_score'),(int,float)) and r['official_score']<1
    assert not (N/'environments'/j['benchmark']/'runs/suz'/j['task']).exists()
    room,reserve=allowance(j)
    routes.append({'job':i,**j,'prior_directory':str(out),'reason':'historical_protocol_retry','release_root':str(N),'remaining_cny':room,'reservation_cny':reserve})
cmd=Path('/proc',str(old['pid']),'cmdline').read_bytes().replace(b'\0',b' ').decode();assert str(N/'dispatch.py') in cmd
os.kill(old['pid'],signal.SIGTERM)
for _ in range(40):
    if not live(old):break
    time.sleep(.25)
assert not live(old)
state=read(N/'queue-state.json');save(N/'history/queue-before-historical-retries.json',state)
active=sum(r['stage']=='running' and live(r) for r in state['rows'].values())
for r in routes:state['rows'][str(r['job'])]={'benchmark':r['benchmark'],'task':r['task'],'stage':'pending','reason':r['reason'],'release_root':str(N)}
save(N/'queue-state.json',state);save(N/'control/retry-routes.json',{'rows':routes})
save(N/'history/dispatcher-before-historical-retries.json',old)
py=P/'opencua-baseline-516-20261026/osworld-repair2/.venv/bin/python'
env=dict(os.environ,PATH=str(py.parent)+':'+os.environ.get('PATH',''),CUDA_VISIBLE_DEVICES='',NVIDIA_VISIBLE_DEVICES='void',OPENBLAS_NUM_THREADS='1',OMP_NUM_THREADS='1')
with (N/'logs/dispatch.log').open('a') as log:
    proc=subprocess.Popen([str(py),'-u',str(N/'dispatch_v2.py')],cwd=N,env=env,stdin=subprocess.DEVNULL,stdout=log,stderr=log,start_new_session=True)
launch={'pid':proc.pid,'start_ticks':identity(proc.pid),'started':time.time(),'release_sha256':release['release_sha256'],'script':'dispatch_v2.py','selected':len(state['rows'])}
save(N/'dispatch-process.json',launch);time.sleep(5);assert proc.poll() is None
v={'time':time.time(),'routes':routes,'workers_adopted':active,'dispatcher':launch,'status':read(N/'status.json')}
save(receipt,v);print(json.dumps(v))
