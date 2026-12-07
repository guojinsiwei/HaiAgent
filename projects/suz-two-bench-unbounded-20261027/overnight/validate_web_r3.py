"""Two exact failing web tasks, clean zero-model environment preflights."""
import json,os,pathlib,subprocess,time
P=pathlib.Path('/data/share/lizh639');C=P/'gui-methods-web-r3-20261028';F=C/'opencua-r1';B=P/'opencua-baseline-516-20261026'
env=dict(os.environ,PATH=str(B/'osworld-repair2/.venv/bin')+os.pathsep+os.environ.get('PATH',''),PYTHONPATH=str(F)+':'+str(B/'osworld-repair1/.venv/lib/python3.12/site-packages'),CUDA_VISIBLE_DEVICES='',NVIDIA_VISIBLE_DEVICES='void',OMP_NUM_THREADS='1',OPENBLAS_NUM_THREADS='1')
state=dict(started=time.time(),passed=False,model_calls=0,checks=[])
(C/'validation').mkdir(exist_ok=True)
for job in [185,228]:
 with (C/'validation'/('job-'+str(job)+'.log')).open('w') as handle:
  proc=subprocess.run([str(B/'webarena_verified/.venv/bin/python'),str(F/'run_job.py'),'--job',str(job),'--preflight'],cwd=F,env=env,stdout=handle,stderr=handle)
 row=dict(source_job=job,passed=proc.returncode==0,finished=time.time(),model_calls=0);state['checks'].append(row)
 (C/'validation-status.json').write_text(json.dumps(state,indent=2))
 if not row['passed']:break
state.update(finished=time.time(),passed=len(state['checks'])==2 and all(r['passed'] for r in state['checks']))
(C/'validation-status.json').write_text(json.dumps(state,indent=2))
if state['passed']:(C/'validated.json').write_text(json.dumps(state,indent=2))
print(json.dumps(state))
