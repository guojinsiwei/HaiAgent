"""Two exact HTTP504 failures: zero-model preflight, precise one-time admission."""
import json,os,pathlib,subprocess,time
P=pathlib.Path('/data/share/lizh639');Q=P/'suz-two-bench-unbounded-20261027';C=P/'gui-methods-web-r3-20261028';F=C/'opencua-r1';B=P/'opencua-baseline-516-20261026'
env=dict(os.environ,PATH=str(B/'osworld-repair2/.venv/bin')+os.pathsep+os.environ.get('PATH',''),PYTHONPATH=str(F)+':'+str(B/'osworld-repair1/.venv/lib/python3.12/site-packages'),CUDA_VISIBLE_DEVICES='',NVIDIA_VISIBLE_DEVICES='void',OPENBLAS_NUM_THREADS='1',OMP_NUM_THREADS='1')
record=Q/'control/reddit504-preflight.json'
assert not record.exists(),'Keep previous checks; do not repeat automatically'
state=dict(started=time.time(),model_calls=0,checks=[],passed=False);record.write_text(json.dumps(state,indent=2))
for job in [235,241]:
 with (C/'validation'/('reddit504-job-'+str(job)+'.log')).open('w') as log:
  run=subprocess.run([str(B/'webarena_verified/.venv/bin/python'),str(F/'run_job.py'),'--job',str(job),'--preflight'],cwd=F,env=env,stdout=log,stderr=log)
 state['checks'].append(dict(job=job,passed=run.returncode==0,model_calls=0,time=time.time()));record.write_text(json.dumps(state,indent=2))
state.update(passed=all(r['passed'] for r in state['checks']),finished=time.time());record.write_text(json.dumps(state,indent=2))
if state['passed'] and time.time()<1793140140:
 source=(Q/'recover_after_switch_r2.py').read_text()
 source=source.replace("quota='HTTP 429' in str(row.get('error',''))+' '+str(row.get('status','')) and row.get('finished',0)<=switched_at","quota=False")
 source=source.replace("key in ('285','328')","key in ('335','341')")
 source=source.replace('control/rollover-recovery.json','control/reddit504-admission.json').replace('engineering-repair-history/api-rollover-r1','engineering-repair-history/reddit504-r3')
 source=source.replace("Q/'dispatch_two_bench.py'","Q/'dispatch_two_bench_maintenance.py'")
 target=Q/'admit_reddit504.py';compile(source,str(target),'exec');target.write_text(source)
 python=B/'osworld-repair2/.venv/bin/python'
 dry=subprocess.run([str(python),str(target),'--dry-run'],capture_output=True,text=True)
 assert dry.returncode==0 and {r[0] for r in json.loads(dry.stdout)['selected']}=={'335','341'}
 with (Q/'control/reddit504-admission.log').open('ab') as log:
  child=subprocess.Popen([str(python),str(target)],stdin=subprocess.DEVNULL,stdout=log,stderr=log,start_new_session=True)
 state['admission_pid']=child.pid;record.write_text(json.dumps(state,indent=2))
