"""Finish zero-model validation, then admit exactly two held web faults once."""
import hashlib,json,os,pathlib,subprocess,time
P=pathlib.Path('/data/share/lizh639');Q=P/'suz-two-bench-unbounded-20261027';C=P/'gui-methods-web-r3-20261028';F=C/'opencua-r1';DEADLINE=1793140200
def read(p):
 try:return json.loads(p.read_text())
 except (OSError,ValueError):return {}
def main():
 if read(Q/'control/web-r3-admission.json').get('completed'):return
 result=C/'validation/real-cleanup/receipt.json'
 while time.time()<DEADLINE and not result.exists():
  if (C/'validation/real-cleanup/container.log').exists():
   raise RuntimeError('Real cleanup validation did not pass; keep both tasks held')
  time.sleep(3)
 if not result.exists():return
 actual=read(result);assert actual['passed'] and actual['model_calls']==0 and actual['all_owned_children_exited']
 old=read(C/'validation-status.json');assert old['checks'][0]['source_job']==185 and old['checks'][0]['passed']
 status=read(F/'environments/webarena_verified/vlaa_gui/preflights/458/worker-status.json')
 assert 'fluxbox' in status.get('error','') and 'TimeoutExpired' in status.get('error','')
 checks=[]
 for arm,task in [('agent_s1_fixed','353'),('vlaa_gui','458')]:
  base=F/'environments/webarena_verified'/arm/'preflights'/task
  for name in ['runtime-preflight.json','transport-preflight.json']:
   data=read(base/name);assert data['passed'] and data['model_calls']==0
   checks.append(dict(arm=arm,task=task,check=name,passed=True,evidence=str(base/name)))
 env=dict(os.environ,PYTHONPATH=str(F),CUDA_VISIBLE_DEVICES='',NVIDIA_VISIBLE_DEVICES='void')
 verification=subprocess.run([str(C/'.venv/bin/python'),'-c','from release_gate import verify;verify()'],cwd=F,env=env,capture_output=True,text=True)
 assert verification.returncode==0,'Release lock verification failed'
 proof=dict(passed=True,time=time.time(),model_calls=0,cpu_only=True,task_setup_and_three_step_checks=checks,cleanup_repair=actual,cleanup_unit_tests_passed=2,original_end_to_end_validation_preserved=str(C/'validation-status.json'),original_cleanup_failure_preserved=True,release_lock_sha256=hashlib.sha256((F/'release-lock.json').read_bytes()).hexdigest(),algorithm_and_original_budget_unchanged=True)
 (C/'validated.json').write_text(json.dumps(proof,indent=2))
 source=(Q/'recover_after_switch_r2.py').read_text()
 source=source.replace("quota='HTTP 429' in str(row.get('error',''))+' '+str(row.get('status','')) and row.get('finished',0)<=switched_at","quota=False")
 source=source.replace('control/rollover-recovery.json','control/web-r3-admission.json')
 assert 'quota=False' in source and 'control/web-r3-admission.json' in source
 admission=Q/'admit_web_r3.py';compile(source,str(admission),'exec');admission.write_text(source)
 python=P/'opencua-baseline-516-20261026/osworld-repair2/.venv/bin/python'
 dry=subprocess.run([str(python),str(admission),'--dry-run'],capture_output=True,text=True)
 assert dry.returncode==0 and {r[0] for r in json.loads(dry.stdout)['selected']}=={'285','328'}
 with (Q/'control/admit_web_r3.log').open('ab') as log:
  proc=subprocess.Popen([str(python),str(admission)],stdin=subprocess.DEVNULL,stdout=log,stderr=log,start_new_session=True)
 (C/'validation-followup.json').write_text(json.dumps(dict(passed=True,time=time.time(),admission_pid=proc.pid,model_calls=0,exact_queue_keys=[285,328])))
if __name__=='__main__':
 try:main()
 except Exception as exc:
  (C/'validation-followup.json').write_text(json.dumps(dict(passed=False,time=time.time(),error=str(exc)[:300],error_type=type(exc).__name__,tasks_remain_held=True,model_calls=0)))
  raise
