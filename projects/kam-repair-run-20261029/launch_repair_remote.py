from pathlib import Path
import json,os,subprocess,sys,time,py_compile
N=Path('/data/share/lizh639/kam-repair-run-20261029'); M=N.parent/'kam-matched100-20261029'
sys.path.insert(0,str(N))
from release_gate import verify
def read(p):return json.loads(p.read_text())
def save(p,x):
    p.parent.mkdir(parents=True,exist_ok=True)
    t=p.with_suffix('.launch.tmp');t.write_text(json.dumps(x,indent=2));t.replace(p)
def identity(pid):
    try:return int(Path('/proc',str(pid),'stat').read_text().rsplit(')',1)[1].split()[19])
    except OSError:return None
assert not (N/'dispatch-process.json').exists(), 'Already launched; inspect instead'
assert not (N/'queue-state.json').exists(), 'Existing repair state'
release=verify()
for b in ['osworld','webarena_verified']:
    g=read(N/'gates'/(b+'.json'));assert g['passed'] and g['release_sha256']==release['release_sha256']
assert read(N/'preflight-logs/web-container-regression.json')['passed']
py_compile.compile(str(N/'repair_dispatch.py'),doraise=True)
assert (N/'accounting/budget.sqlite').resolve()==(M/'accounting/budget.sqlite').resolve()
cfg=read(M/'control/concurrency.json');assert cfg['max_active']==30
save(N/'history/main-concurrency.json',cfg)
save(N/'history/main-queue-at-launch.json',read(M/'queue-state.json'))
selected=read(N/'repair-plan.json')['selected']; assert len(selected)==10
for row in selected:
    prior=read(Path(row['prior_result']))
    assert not isinstance(prior.get('official_score'),(float,int)) or prior['official_score']<1
save(N/'history/launch-authorization.json',{'time':time.time(),'scope':'Engineering failures only; skip official passes; original shared budget; preserve original runs','jobs':[r['job'] for r in selected],'release':release,'combined_concurrency':30})
cfg['max_active']=26;save(M/'control/concurrency.json',cfg)
py=N.parent/'opencua-baseline-516-20261026/osworld-repair2/.venv/bin/python'
env=dict(os.environ,PATH=str(py.parent)+':'+os.environ.get('PATH',''),CUDA_VISIBLE_DEVICES='',NVIDIA_VISIBLE_DEVICES='void')
log=(N/'logs/repair-dispatch.log').open('a')
try:
    p=subprocess.Popen([str(py),'-u',str(N/'repair_dispatch.py')],cwd=N,env=env,stdout=log,stderr=log,start_new_session=True)
except Exception:
    cfg['max_active']=30;save(M/'control/concurrency.json',cfg);raise
receipt={'pid':p.pid,'start_ticks':identity(p.pid),'started':time.time(),'release_sha256':release['release_sha256'],'selected':len(selected)}
save(N/'dispatch-process.json',receipt)
time.sleep(2)
if p.poll() is not None:
    cfg['max_active']=30;save(M/'control/concurrency.json',cfg)
    raise RuntimeError('Repair dispatcher exited: '+(N/'logs/repair-dispatch.log').read_text()[-2000:])
print(json.dumps({'launch':receipt,'status':read(N/'status.json')}))
