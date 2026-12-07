"""Run a real zero-model OS preflight, then resume only missing-ready failures."""
from pathlib import Path
import fcntl,importlib.util,json,os,subprocess,sys,time
P=Path('/data/share/lizh639');N=P/'kam-yz-engineering-rerun-20261029';C=P/'kam-yz-login-repair-20261030'
PY=P/'opencua-baseline-516-20261026/osworld-repair2/.venv/bin/python'
sys.path.insert(0,str(N));from dispatch import read,save,live,identity
receipt=N/'history/os-ready-repair.json';assert not receipt.exists(),'Inspect prior repair receipt before repeating'
expected={'9','13','21','22','26','31','49'}
state=read(N/'queue-state.json');selected={k for k,r in state['rows'].items() if r['stage']=='engineering_failure'}
assert selected==expected,selected
for key in selected:
    row=state['rows'][key];assert row['benchmark']=='osworld' and row.get('release_root')==str(C)
    log=(C/'logs'/(key+'.log')).read_text()
    assert 'FileNotFoundError' in log and '/environments/osworld/runtime-ready.json' in log
    out=C/'environments/osworld/runs/suz'/row['task']
    assert not out.is_symlink() and out.resolve().parent==(C/'environments/osworld/runs/suz').resolve()
    assert read(out/'result.json').get('official_score') is None,'Preserve scored attempts'
assert not (N/'STOP').exists()
temporary=C/'control/preflight-temporary';temporary.mkdir(parents=True,exist_ok=True)
env=dict(os.environ,PATH=str(PY.parent)+':'+os.environ.get('PATH',''),TMPDIR=str(temporary),TMP=str(temporary),TEMP=str(temporary),
    CUDA_VISIBLE_DEVICES='',NVIDIA_VISIBLE_DEVICES='void',OPENBLAS_NUM_THREADS='1',OMP_NUM_THREADS='1')
save(N/'history/os-ready-repair-started.json',{'time':time.time(),'repair_pid':os.getpid(),'jobs':sorted(map(int,selected)),'stage':'real_os_preflight','model_calls':0})
if '--resume-ready' not in sys.argv:
    with (C/'preflight-logs/os-ready-repair.log').open('w') as log:
        code=subprocess.run([str(PY),'-u',str(C/'run_job.py'),'--job','0','--preflight'],cwd=C,env=env,stdin=subprocess.DEVNULL,stdout=log,stderr=subprocess.STDOUT).returncode
    assert code==0,'Real OS preflight failed; leave queue untouched and inspect log'
spec=importlib.util.spec_from_file_location('repaired_os_common',C/'environments/osworld/common.py');module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)
ready=module.verify_ready();gate=read(C/'environments/osworld/runtime-ready.json');assert gate['passed'] and gate['model_calls']==0
assert read(C/'gates/osworld.json')['passed']
lock=(N/'dispatch.lock').open('a');fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
old=read(N/'dispatch-process.json');assert not live(old),'Do not edit a running dispatcher queue'
state=read(N/'queue-state.json');save(N/'history/queue-before-os-ready-repair.json',state)
archived=[]
for key in selected:
    row=state['rows'][key];assert row['stage']=='engineering_failure'
    out=C/'environments/osworld/runs/suz'/row['task'];dest=C/'history/os-ready-failed-attempts'/row['task']
    if out.exists():
        assert not dest.exists(),'Never overwrite an archived attempt'
        dest.parent.mkdir(parents=True,exist_ok=True);out.rename(dest);archived.append(str(dest))
    row.update(stage='pending',os_ready_repaired_at=time.time(),engineering_repair='real_os_preflight_generated_missing_runtime_ready')
save(N/'queue-state.json',state);save(N/'history/dispatcher-before-os-ready-repair.json',old)
lock.close()
with (N/'logs/dispatch.log').open('a') as log:
    proc=subprocess.Popen([str(PY),'-u',str(N/'dispatch_v2.py')],cwd=N,env=env,stdin=subprocess.DEVNULL,stdout=log,stderr=log,start_new_session=True)
launch={'pid':proc.pid,'start_ticks':identity(proc.pid),'started':time.time(),'script':'dispatch_v2.py','selected':len(state['rows']),
    'release_sha256':read(N/'dispatch-process.json')['release_sha256']}
save(N/'dispatch-process.json',launch);time.sleep(5);assert proc.poll() is None,'Inspect dispatcher startup log'
save(receipt,{'time':time.time(),'resumed_jobs':sorted(map(int,selected)),'archived_failed_attempts':archived,'real_os_preflight':gate,'dispatcher':launch,'status':read(N/'status.json')})
print(json.dumps({'resumed_jobs':sorted(map(int,selected)),'status':read(N/'status.json')}))
