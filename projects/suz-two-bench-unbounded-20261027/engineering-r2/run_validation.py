"""Finite repair validation: mocks, two metered format canaries, CPU GUI/grading."""
import json,os,pathlib,subprocess,sys,time
P=pathlib.Path('/data/share/lizh639');C=P/'gui-methods-transport-r2-20261027';F=C/'opencua-r1';PY=P/'opencua-baseline-516-20261026/osworld-repair2/.venv/bin/python';BPY=C/'.venv/bin/python'
def save(p,d):p.parent.mkdir(parents=True,exist_ok=True);t=p.with_suffix('.tmp');t.write_text(json.dumps(d,indent=2));t.replace(p)
env=dict(os.environ,PATH=str(PY.parent)+os.pathsep+os.environ.get('PATH',''),PYTHONPATH=str(F)+':'+str(P/'opencua-baseline-516-20261026/osworld-repair1/.venv/lib/python3.12/site-packages'),CUDA_VISIBLE_DEVICES='',NVIDIA_VISIBLE_DEVICES='void',OMP_NUM_THREADS='1',OPENBLAS_NUM_THREADS='1')
(C/'validation').mkdir(exist_ok=True)
state=dict(started=time.time(),model='glm-5.3-flash',cpu_only=True,checks=[],passed=False)
def check(label,cmd,cwd=F):
 log=C/'validation'/(label+'.log')
 with log.open('w') as handle:r=subprocess.run([str(x) for x in cmd],cwd=cwd,env=env,stdout=handle,stderr=handle)
 row=dict(label=label,passed=r.returncode==0,exit_code=r.returncode,log=str(log),finished=time.time());state['checks'].append(row);save(C/'validation-status.json',state)
 if r.returncode:raise RuntimeError(label+' failed: '+str(log))
try:
 check('response-parser',[PY,C/'test_transport_response.py'])
 check('metered-recovery',[PY,C/'test_runtime_recovery.py'])
 check('release-and-executor',[BPY,'-c',"from pathlib import Path;from release_gate import verify;print(verify());from adapters.runtime_preflight import verify_runtime;p=Path('validation-r2-executor');p.mkdir(exist_ok=True);verify_runtime(p)"])
 check('provider-wire-canary',[PY,C/'provider_canary.py'])
 # Both exact zero-call boot-failure tasks get real reset/actions/grading checks.
 for index,label in [(16,'asm-failed-boot'),(29,'agent-s-failed-boot')]:
  check(label,[BPY,F/'run_job.py','--job',index,'--preflight'])
 check('web-real-preflight',[P/'opencua-baseline-516-20261026/webarena_verified/.venv/bin/python',F/'run_job.py','--job',150,'--preflight'])
 state.update(passed=True,finished=time.time());save(C/'validated.json',state)
except Exception as exc:
 state.update(error=type(exc).__name__+': '+str(exc),finished=time.time())
finally:save(C/'validation-status.json',state)
print(json.dumps(state),flush=True)
if not state['passed']:raise SystemExit(1)
