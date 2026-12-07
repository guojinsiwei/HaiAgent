from pathlib import Path
import concurrent.futures,hashlib,importlib.util,json,os,subprocess,time
P=Path('/data/share/lizh639');D=P/'gui-priority-repair-20261030';PY=P/'opencua-baseline-516-20261026/osworld-repair2/.venv/bin/python'
read=lambda p:json.loads(p.read_text())
def save(p,v):p.parent.mkdir(parents=True,exist_ok=True);p.write_text(json.dumps(v,indent=2))
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
roots=read(D/'build.json')['releases'];R=Path(roots[0]['root']);F=Path(roots[1]['root']);B=Path(roots[2]['root'])
env=dict(os.environ,PATH=str(PY.parent)+':'+os.environ['PATH'],CUDA_VISIBLE_DEVICES='',NVIDIA_VISIBLE_DEVICES='void',OPENBLAS_NUM_THREADS='1',OMP_NUM_THREADS='1',PYTHONPATH=str(P/'private-network-ipam-r7-20261028'),SUZ_PRIVATE_IPAM='1')
def execute(name,command,cwd,environment=env):
    with (D/(name+'.log')).open('w') as log:
        code=subprocess.run(list(map(str,command)),cwd=cwd,env=environment,stdout=log,stderr=log).returncode
    save(D/(name+'.json'),dict(passed=code==0,exit_code=code,time=time.time(),model_calls=0))
    print(name,code,flush=True)
    if code:print((D/(name+'.log')).read_text()[-2000:],flush=True)
    return code==0
# Regression gates on unchanged methods and modified harness before preflights.
benv={**env,'PYTHONPATH':str(F)+':'+str(F/'tests')+':'+str(P/'opencua-baseline-516-20261026/osworld-repair1/.venv/lib/python3.12/site-packages')}
assert execute('baseline-tests',[F.parent/'.venv/bin/python','-m','unittest','discover','-s','tests','-v'],F,benv)
assert execute('yz-tests',[PY,'-m','unittest','discover','-s','tests','-v'],R/'SUZ')
# Enforce the shared startup gate on every new arm.
for root in [R,F,B]:
    for path in (root/'environments').glob('**/runtime_guard.py'):
        text=path.read_text()
        import re
        text=re.sub(r"CONTROL=Path\('[^']+'\)","CONTROL=Path('/data/share/lizh639/kam-yz-engineering-rerun-20261029/control/environment-start')",text)
        text=text.replace('for index in range(1):','for index in range(2):')
        path.write_text(text)
    lock=read(root/'release-lock.json');lock['files']={name:sha(root/name) for name in lock['files']};save(root/'release-lock.json',lock)
def index(root,bench,task=None,arm=None):
    return next(i for i,j in enumerate(read(root/'jobs.json')) if j['benchmark']==bench and (task is None or j['task']==task) and (arm is None or j.get('arm')==arm))
probes=[('yz-shopping',R,index(R,'webarena_verified','690')),
        ('baseline-os',F,index(F,'osworld',arm='vlaa_gui')),
        ('baseline-admin',F,index(F,'webarena_verified','779','vlaa_gui')),
        ('yz-reddit',R,index(R,'webarena_verified','649')),
        ('yz-os',R,index(R,'osworld'))]
def run_probe(item):
    name,root,job=item
    interpreter=P/'opencua-baseline-516-20261026/webarena_verified/.venv/bin/python' if 'admin' in name or 'shopping' in name or 'reddit' in name else PY
    return execute(name,[interpreter,'-u',root/'run_job.py','--job',job,'--preflight'],root)
with concurrent.futures.ThreadPoolExecutor(2) as pool:passed=list(pool.map(run_probe,probes))
save(D/'preflight-summary.json',dict(passed=all(passed),probes=[dict(name=p[0],passed=ok) for p,ok in zip(probes,passed)],model_calls=0,time=time.time()))
assert all(passed)
