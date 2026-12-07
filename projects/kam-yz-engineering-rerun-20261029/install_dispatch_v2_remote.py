"""Adopt running workers; route queued and failed tasks to a verified release."""
from pathlib import Path
import importlib.util,json,os,signal,subprocess,sys,time
P=Path('/data/share/lizh639');N=P/'kam-yz-engineering-rerun-20261029';C=P/'kam-yz-login-repair-20261030'
sys.path.insert(0,str(N));from dispatch import read,save,live,identity
from dispatch_v2 import verify_worker_ready
receipt=N/'history/login-release-handoff.json';assert not receipt.exists(),'Already installed; inspect receipt'
releases={}
for root in [N,C]:
    spec=importlib.util.spec_from_file_location(root.name,root/'release_gate.py');module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)
    releases[root.name]=module.verify()
    for b in ['osworld','webarena_verified']:
        gate=read(root/'gates'/(b+'.json'));assert gate.get('passed') and gate['release_sha256']==releases[root.name]['release_sha256']
    assert read(root/'preflight-logs/web-container-regression.json').get('passed')
    verify_worker_ready(root)
assert read(C/'history/shopping-login-validation.json').get('passed'),'Real shopping authentication proof required'
assert (N/'control/concurrency.json').read_bytes()==(C/'control/concurrency.json').read_bytes()
assert (C/'accounting').resolve()==(N/'accounting').resolve()
prior=read(N/'dispatch-process.json');assert live(prior)
cmd=Path('/proc',str(prior['pid']),'cmdline').read_bytes().replace(b'\0',b' ').decode();assert str(N/prior.get('script','dispatch.py')) in cmd
os.kill(prior['pid'],signal.SIGTERM)
for _ in range(40):
    if not live(prior):break
    time.sleep(.25)
assert not live(prior)
state=read(N/'queue-state.json');save(N/'history/queue-before-login-handoff.json',state)
jobs=read(N/'jobs.json');plan={str(r['job']):r for r in read(N/'rollout-plan.json')['selected']};routes=[]
supplemental={str(r['job']):r for r in read(N/'control/retry-routes.json').get('rows',[])}
for key,route in supplemental.items():plan[key]=route
roots=[P/n for n in ['kam-matched100-20261029','kam-repair-run-20261029','kam-stability-rollout-20261029',N.name,C.name]]
def passed(job):
    j=jobs[job]
    return any(isinstance(v:=(read(root/'environments'/j['benchmark']/'runs/suz'/j['task']/'result.json').get('official_score')),(int,float)) and v>=1 for root in roots)
active=sum(r['stage']=='running' and live(r) for r in state['rows'].values())
assert all(key in state['rows'] and key in plan for key in ['8','50','65','68']),'Historical retries must already be registered'
for key,row in state['rows'].items():
    if row['stage'] not in ['pending','engineering_failure']:continue
    if passed(int(key)):
        row.update(stage='preserved_pass');continue
    item=dict(plan[key]);item['release_root']=str(C)
    if row['stage']=='engineering_failure':
        item.update(prior_directory=str(Path(row.get('release_root',str(N)))/'environments'/row['benchmark']/'runs/suz'/row['task']),reason='engineering_retry',priority=-1)
        row['prior_failed_attempt']={k:row.get(k) for k in ['pid','start_ticks','score','result','finished','release_root']}
    out=C/'environments'/row['benchmark']/'runs/suz'/row['task'];assert not out.exists()
    row.update(stage='pending',release_root=str(C),release_routed_at=time.time());routes.append(item)
for item in routes:supplemental[str(item['job'])]=item
save(N/'control/retry-routes.json',{'created':time.time(),'rows':list(supplemental.values()),'historical_retry_jobs':[8,50,65,68],'release':releases[C.name]})
save(N/'queue-state.json',state);save(N/'history/dispatcher-before-login-handoff.json',prior)
py=P/'opencua-baseline-516-20261026/osworld-repair2/.venv/bin/python';env=dict(os.environ,PATH=str(py.parent)+':'+os.environ.get('PATH',''),CUDA_VISIBLE_DEVICES='',NVIDIA_VISIBLE_DEVICES='void',OPENBLAS_NUM_THREADS='1',OMP_NUM_THREADS='1')
with (N/'logs/dispatch.log').open('a') as log:
    proc=subprocess.Popen([str(py),'-u',str(N/'dispatch_v2.py')],cwd=N,env=env,stdin=subprocess.DEVNULL,stdout=log,stderr=log,start_new_session=True)
launch={'pid':proc.pid,'start_ticks':identity(proc.pid),'started':time.time(),'release_sha256':releases[N.name]['release_sha256'],'script':'dispatch_v2.py','selected':len(state['rows'])}
save(N/'dispatch-process.json',launch);time.sleep(5);assert proc.poll() is None,'Dispatcher exited; inspect log'
v={'time':time.time(),'dispatcher':launch,'releases':releases,'workers_adopted':active,'routed_jobs':[i['job'] for i in routes],'status':read(N/'status.json')}
save(receipt,v);print(json.dumps(v))
