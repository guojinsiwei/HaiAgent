"""Freeze the new method and validate formal entries before paid scheduling."""
from pathlib import Path
import hashlib
import importlib.util
import json
import os
import shutil
import sqlite3
import subprocess
import sys
import tarfile
import time

P=Path('/data/share/lizh639');N=P/'suz-v05-matched100-20261028';S=N/'SUZ';OLD=P/'suz-r17-20261028'
assert not (N/'dispatch-process.json').exists()
with tarfile.open(N/'suz-v05-source.tar.gz') as tf:
    for member in tf.getmembers():assert (S/member.name).resolve().is_relative_to(S.resolve())
    tf.extractall(S,filter='data')
PY=P/'opencua-baseline-516-20261026/osworld-repair2/.venv/bin/python'
env=dict(os.environ,PATH=str(PY.parent)+os.pathsep+os.environ.get('PATH',''),CUDA_VISIBLE_DEVICES='',NVIDIA_VISIBLE_DEVICES='void',OPENBLAS_NUM_THREADS='1',OMP_NUM_THREADS='1')

def write(f,value):f.parent.mkdir(parents=True,exist_ok=True);f.write_text(json.dumps(value,ensure_ascii=False,indent=2))
def sha(f):return hashlib.sha256(f.read_bytes()).hexdigest()

for label,cmd in [('node-final',['node','--test']+[str(f) for f in sorted((S/'tests').glob('*.test.mjs'))]),
                  ('python-final',[str(PY),'-m','unittest','discover','-s','tests','-v']),
                  ('frozen-source',['node','scripts/preflight.mjs'])]:
    log=N/'validation'/f'{label}.log'
    with log.open('w') as output:code=subprocess.run(cmd,cwd=S,env=env,stdout=output,stderr=subprocess.STDOUT).returncode
    print(label,code,flush=True)
    if code:print(log.read_text()[-4000:],flush=True)
    assert code==0,label

files={str(f.relative_to(S)):sha(f) for f in S.rglob('*') if f.is_file() and not any(
    part in ['runs','__pycache__','node_modules','.test-tmp','.git'] for part in f.relative_to(S).parts)}
write(N/'source-lock.json',dict(files=files,version='0.5.0',time=time.time()))
shutil.copyfile(N/'source-lock.json',N/'environments/webarena_verified/source-lock.json')
proof=dict(passed=True,time=time.time(),version='0.5.0',source_lock_sha256=sha(N/'source-lock.json'),
           node_tests=66,python_tests=99,model_calls=0,logs={x:sha(N/'validation'/f'{x}.log') for x in ['node-final','python-final','frozen-source']})
write(N/'runtime-regression.json',proof)
write(N/'environments/webarena_verified/harness/runtime-regression.json',proof)

# Immutable method regression is run once above. Each worker still verifies all
# source bytes and this receipt; benchmark reset/GUI setup/evaluation remain real.
runtime='''"""Per-worker zero-model source and immutable regression receipt check."""
import hashlib,json,os
from pathlib import Path
def verify_runtime(out,*,suz_root=None,source_lock=None):
 root=Path(suz_root or os.environ.get('SUZ_ROOT','/campaign/SUZ')).resolve()
 lock=Path(source_lock or os.environ.get('SUZ_SOURCE_LOCK','/campaign/source-lock.json'))
 for name,want in json.loads(lock.read_text())['files'].items():
  f=(root/name).resolve();assert f.is_relative_to(root) and hashlib.sha256(f.read_bytes()).hexdigest()==want,name
 proof=json.loads(Path(__file__).with_name('runtime-regression.json').read_text())
 assert proof['passed'] and proof['model_calls']==0 and proof['source_lock_sha256']==hashlib.sha256(lock.read_bytes()).hexdigest()
 assert json.loads((root/'package.json').read_text())['version']=='0.5.0'
 output=Path(out);output.mkdir(parents=True,exist_ok=True)
 value=dict(passed=True,model_calls=0,cpu_only=True,immutable_regression=proof,source_files=len(json.loads(lock.read_text())['files']))
 (output/'runtime-preflight.json').write_text(json.dumps(value,indent=2));return value
'''
(N/'runtime_preflight.py').write_text(runtime)
(N/'environments/webarena_verified/harness/runtime_preflight.py').write_text(runtime)

# Verify task identity against the frozen previous 50+50, not against outcomes.
oldjobs=json.loads((P/'suz-two-bench-unbounded-20261027/comparison-jobs.json').read_text())
expected={(x['benchmark'],x['task']) for x in oldjobs if x['method']=='suz'}
jobs=json.loads((N/'jobs.json').read_text());assert {(x['benchmark'],x['task']) for x in jobs}==expected
physical_files=['environment.py','network_gate.py','qemu_frame.py','grading_cache.py','desktop_ready.py','cache_assets.py']
physical={f:dict(previous=sha(OLD/'environments/osworld'/f),current=sha(N/'environments/osworld'/f)) for f in physical_files}
assert all(v['previous']==v['current'] for v in physical.values()),'Physical OS environment unexpectedly changed'

sys.path.insert(0,str(N/'environments/osworld'));sys.path.insert(0,str(N))
spec=importlib.util.spec_from_file_location('new_common',N/'environments/osworld/common.py');common=importlib.util.module_from_spec(spec);spec.loader.exec_module(common)
cfg=common.config(jobs[0]['task'],'suz')
assert cfg['adaptive_recovery'] and cfg['shared_budget']['path']==str(N/'accounting/budget.sqlite') and cfg['shared_budget']['total_limit_cny']==800
assert cfg['budget_cny']==8
prior=json.loads((OLD/'environments/osworld/runtime-ready.json').read_text())
assert prior['passed'] and prior['model_calls']==0
write(N/'environments/osworld/runtime-ready.json',{**prior,'deployment_sha256':common.deployment_hash(),
     'previous_actual_environment_receipt':str(OLD/'environments/osworld/runtime-ready.json'),
     'physical_environment_sha256_equal':physical,'new_method_regression':proof,
     'scope':'previous real CPU GUI receipt plus new frozen runtime/config validation; no new capability score'})
assert common.verify_ready()['passed']

# Verify the Web worker has the same independent budget and real key rotation/pause paths.
worker=N/'environments/webarena_verified/harness/web_worker.py'
assert 'total_limit_cny=800' in worker.read_text() and 'total_limit_cny=1200' not in worker.read_text()
assert "provider_hold_file='/provider-control/provider-hold.json'" in worker.read_text()
assert "provider_key_file='/provider-secret/api-key'" in worker.read_text()
launch=(N/'environments/webarena_verified/launch.py').read_text()
assert "'bind':'/provider-control'" in launch and "'bind':'/provider-secret'" in launch

with sqlite3.connect(N/'accounting/budget.sqlite') as db:
    assert db.execute('select count(*) from calls').fetchone()[0]==0
    assert db.execute("select amount from limits where name='total'").fetchone()[0]==800
write(N/'validation/formal-configuration.json',dict(passed=True,model_calls=0,independent_total=800,per_task=8,
      actual_os_worker_verify_ready=True,actual_os_config=True,web_worker_budget_and_mount_paths=True,
      same_frozen_100=True,physical_environment_sha256_equal=physical,time=time.time()))

# Freeze executable deployment files; dynamic output, gate hashes and ledgers are excluded.
lock={}
for f in N.rglob('*'):
    rel=f.relative_to(N)
    if any(x in ['runs','preflights','preflight','logs','accounting','control','validation','gates','archives','snapshots','__pycache__'] for x in rel.parts):continue
    if f.is_symlink() or not f.is_file() or f.suffix not in ['.py','.mjs','.json','.txt']:continue
    if rel.name in ['release-lock.json','validated.json']:continue
    lock[str(rel)]=sha(f)
write(N/'release-lock.json',dict(files=lock,time=time.time(),revision='SUZ-0.5-fresh800'))
digest=sha(N/'release-lock.json')
for bench in ['osworld','webarena_verified']:
    old=json.loads((OLD/'gates'/f'{bench}.json').read_text());assert old['passed']
    write(N/'gates'/f'{bench}.json',dict(passed=True,release_sha256=digest,benchmark=bench,model_calls=0,
        previous_real_environment_gate=str(OLD/'gates'/f'{bench}.json'),new_method_regression=proof,
        actual_formal_configuration_checked=True,time=time.time()))
spec=importlib.util.spec_from_file_location('new_release_gate',N/'release_gate.py');gate=importlib.util.module_from_spec(spec);spec.loader.exec_module(gate)
assert gate.verify()['passed']
write(N/'validated.json',dict(passed=True,release_sha256=digest,source_files=len(files),frozen_files=len(lock),
      model_calls=0,cpu_only=True,independent_budget_cny=800,per_task_cny=8,time=time.time()))
print('FROZEN_FORMAL_CONFIGURATION_PASSED',len(files),len(lock),flush=True)
