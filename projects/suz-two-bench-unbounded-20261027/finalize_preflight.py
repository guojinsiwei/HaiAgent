"""Finalize source locks, then launch two finite zero-model preflight processes."""
import hashlib,json,os,pathlib,shutil,subprocess,time
P=pathlib.Path('/data/share/lizh639');Q=P/'suz-two-bench-unbounded-20261027';R=P/'suz-semantic-3bench-20261027';M=P/'gui-methods-3x80-20261026/opencua-r1';N=P/'suz-v04-android30-20261027';ST=P/'two-bench-staging-20261027'
PY=P/'opencua-baseline-516-20261026/osworld-repair2/.venv/bin/python'
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def save(p,x):p.write_text(json.dumps(x,indent=2))
assert not (Q/'launched.json').exists()
# Carry the already-tested grading checkpoint/deadline repair into the new SUZ copy.
shutil.copy2(M/'opencua_base/python/run_osworld.py',Q/'SUZ/python/run_osworld.py')
shutil.copy2(M/'opencua_base/python/deadline_guard.py',Q/'SUZ/python/deadline_guard.py')
for name in ['run_job.py']:
 shutil.copy2(R/name,Q/name)
source={p.relative_to(Q/'SUZ').as_posix():sha(p) for p in (Q/'SUZ').rglob('*') if p.is_file() and '__pycache__' not in p.parts and p.suffix!='.pyc'}
save(Q/'source-lock.json',dict(files=source));save(Q/'environments/webarena_verified/source-lock.json',dict(files=source))
release={p.relative_to(Q).as_posix():sha(p) for p in Q.rglob('*') if p.is_file() and not p.is_symlink() and '__pycache__' not in p.parts and p.suffix in ['.py','.mjs','.js','.json'] and not any(s in p.parts for s in ['baseline-source-before-repair','accounting','control','validation','runs','preflights','gates','assets','OSWorld','.venv','vm','secrets','sites']) and p.name not in ['release-lock.json','runtime-ready.json','staged.json','experiment.json'] and 'cohorts' not in p.parts}
save(Q/'release-lock.json',dict(files=release,created=time.time(),local_execution_patch=True))
(Q/'release_gate.py').write_text('''import hashlib,json
from pathlib import Path
R=Path(__file__).resolve().parent
def verify():
 for name,digest in json.loads((R/'release-lock.json').read_text())['files'].items():
  assert hashlib.sha256((R/name).read_bytes()).hexdigest()==digest,name
 return dict(passed=True,release_sha256=hashlib.sha256((R/'release-lock.json').read_bytes()).hexdigest(),model_calls=0)
''')
env=dict(os.environ,PATH=str(PY.parent)+os.pathsep+os.environ.get('PATH',''),CUDA_VISIBLE_DEVICES='',NVIDIA_VISIBLE_DEVICES='void',OMP_NUM_THREADS='1',OPENBLAS_NUM_THREADS='1')
with (Q/'validation/limits-and-pause-tests.log').open('w') as log:
 result=subprocess.run([str(PY),str(ST/'test_limits_and_pause.py')],cwd=Q,env=env,stdout=log,stderr=log)
assert result.returncode==0,'Limits/pause tests failed: see validation log'
if not (Q/'validation/runtime/runtime-preflight.json').exists():
 with (Q/'validation/suz-role-tests.log').open('w') as log:
  result=subprocess.run([str(PY),'-c',"from runtime_preflight import verify_runtime;verify_runtime('validation/runtime',suz_root='SUZ',source_lock='source-lock.json')"],cwd=Q,env=env,stdout=log,stderr=log)
 assert result.returncode==0,'Actual upgraded role gate failed'
(M/'validation-budgetonly-runtime').mkdir(exist_ok=True)
with (Q/'validation/baseline-runtime.log').open('w') as log:
 result=subprocess.run([str(M.parent/'.venv/bin/python'),'-c',"from release_gate import verify;print(verify());from adapters.runtime_preflight import verify_runtime;print(verify_runtime('validation-budgetonly-runtime'))"],cwd=M,env={**env,'PYTHONPATH':str(M)+':'+str(P/'opencua-baseline-516-20261026/osworld-repair1/.venv/lib/python3.12/site-packages')},stdout=log,stderr=log)
assert result.returncode==0,'Baseline runtime verification failed'
jobs=json.loads((Q/'jobs.json').read_text());selected=json.loads((Q/'evaluation-cohort-v2.json').read_text())['selected_jobs'];processes=[]
for b in ['osworld','webarena_verified']:
 i=selected[b][0];job=jobs[i]
 if b=='osworld':cmd=[str(PY),'-u',str(Q/'environments/osworld/preflight_os.py'),'--task-id',job['task']]
 else:cmd=[str(PY),'-u',str(Q/'run_job.py'),'--job',str(i),'--preflight']
 log=(Q/'validation'/(b+'-preflight.log')).open('w');proc=subprocess.Popen(cmd,cwd=Q,env=env,stdout=log,stderr=log,start_new_session=True);log.close()
 processes.append(dict(benchmark=b,pid=proc.pid,task=job['task'],model_calls=0))
save(Q/'preflight-processes.json',dict(time=time.time(),processes=processes,tests_passed=True,model_calls=0))
print(json.dumps(dict(preflights=processes,tests_passed=True,model_calls=0)))
