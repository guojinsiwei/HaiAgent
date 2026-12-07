from pathlib import Path
import json,os,subprocess,sys,time
N=Path('/data/share/lizh639/kam-yz-engineering-rerun-20261029');P=N.parent
sys.path.insert(0,str(N));from release_gate import verify
def read(p):return json.loads(p.read_text())
release=verify()
assert not (N/'dispatch-process.json').exists(),'Already launched; inspect instead'
assert not (N/'STOP').exists()
for b in ['osworld','webarena_verified']:
    gate=read(N/'gates'/(b+'.json'));assert gate.get('passed') and gate['release_sha256']==release['release_sha256']
assert read(N/'preflight-logs/web-container-regression.json')['passed']
assert (N/'accounting').resolve()==P/'kam-matched100-20261029/accounting'
cfg=read(N/'control/concurrency.json');assert cfg['max_active']==30 and cfg['osworld']==cfg['webarena_verified']==15
for pool,limit in [('model',30),('controller',2)]:assert read(N/'control/admission'/pool/'settings.json')['max_inflight']==limit
for root in [P/'kam-matched100-20261029',P/'kam-repair-run-20261029',P/'kam-stability-rollout-20261029']:
    r=read(root/'dispatch-process.json')
    stat=Path('/proc',str(r['pid']),'stat')
    if stat.exists():
        fields=stat.read_text().rsplit(')',1)[1].split()
        assert fields[0] in ('Z','X') or int(fields[19])!=r['start_ticks'],'Old dispatcher still running'
py=P/'opencua-baseline-516-20261026/osworld-repair2/.venv/bin/python'
env=dict(os.environ,PATH=str(py.parent)+':'+os.environ.get('PATH',''),CUDA_VISIBLE_DEVICES='',NVIDIA_VISIBLE_DEVICES='void',OPENBLAS_NUM_THREADS='1',OMP_NUM_THREADS='1')
with (N/'logs/dispatch.log').open('a') as log:
    proc=subprocess.Popen([str(py),'-u',str(N/'dispatch.py')],cwd=N,env=env,stdout=log,stderr=log,start_new_session=True)
receipt={'pid':proc.pid,'start_ticks':int(Path('/proc',str(proc.pid),'stat').read_text().rsplit(')',1)[1].split()[19]),'started':time.time(),'release_sha256':release['release_sha256'],'selected':len(read(N/'rollout-plan.json')['selected'])}
(N/'dispatch-process.json').write_text(json.dumps(receipt,indent=2))
time.sleep(3)
assert proc.poll() is None,'Dispatcher exited; inspect dispatch.log'
print(json.dumps({'launch':receipt,'status':read(N/'status.json')}))
