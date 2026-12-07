"""Recheck the two held Reddit504 tasks after private network allocation repair."""
import fcntl,hashlib,json,os,pathlib,signal,subprocess,time
P=pathlib.Path('/data/share/lizh639');Q=P/'suz-two-bench-unbounded-20261027';C=P/'gui-methods-web-r3-20261028';F=C/'opencua-r1';IPAM=P/'private-network-ipam-r7-20261028';B=P/'opencua-baseline-516-20261026'
record=Q/'control/reddit504-preflight-ipam-r7.json'
def read(path):
 try:return json.loads(path.read_text())
 except (OSError,ValueError):return {}
def save(path,data):
 path.parent.mkdir(parents=True,exist_ok=True);temporary=path.with_name(path.name+'.reddit.tmp');temporary.write_text(json.dumps(data,indent=2));temporary.replace(path)
def main():
 assert not record.exists(),'Do not repeat the same validation revision'
 assert read(IPAM/'validated.json').get('passed') and read(C/'validated.json').get('passed')
 previous=read(Q/'control/reddit504-preflight.json');assert previous.get('finished') and previous.get('passed') is False
 state=dict(started=time.time(),model_calls=0,checks=[],passed=False,network_overlay='private-ipam-r7');save(record,state)
 for task in ['407','636']:
  old=F/'environments/webarena_verified/asm/preflights'/task
  if old.exists():
   assert old.resolve().is_relative_to(C.resolve());history=C/'validation/preflight-network-history'/(task+'-'+str(time.time_ns()));history.parent.mkdir(parents=True,exist_ok=True);old.rename(history)
 env=dict(os.environ,PATH=str(B/'osworld-repair2/.venv/bin')+os.pathsep+os.environ.get('PATH',''),PYTHONPATH=str(IPAM)+':'+str(F)+':'+str(B/'osworld-repair1/.venv/lib/python3.12/site-packages'),SUZ_PRIVATE_IPAM='1',CUDA_VISIBLE_DEVICES='',NVIDIA_VISIBLE_DEVICES='void',OMP_NUM_THREADS='1',OPENBLAS_NUM_THREADS='1')
 for job in [235,241]:
  with (C/'validation'/('reddit504-r7-job-'+str(job)+'.log')).open('w') as log:
   trial=subprocess.run([str(B/'webarena_verified/.venv/bin/python'),str(F/'run_job.py'),'--job',str(job),'--preflight'],cwd=F,env=env,stdout=log,stderr=log)
  state['checks'].append(dict(job=job,passed=trial.returncode==0,model_calls=0,time=time.time()));save(record,state)
 state.update(passed=all(item['passed'] for item in state['checks']),finished=time.time());save(record,state)
 if not state['passed'] or time.time()>1793140140:return
 assert not (Q/'STOP').exists();pause='temporary precise Reddit504 repair admission';(Q/'STOP').write_text(pause);time.sleep(20)
 old=read(Q/'dispatch-process.json');pid=old['pid'];command=pathlib.Path('/proc',str(pid),'cmdline').read_bytes().split(b'\0');script=next(pathlib.Path(a.decode()) for a in command if a.endswith(b'.py') and pathlib.Path(a.decode()).parent==Q and pathlib.Path(a.decode()).name.startswith('dispatch_two_bench_'))
 assert script.is_file() and script.resolve().is_relative_to(Q.resolve())
 alive={k:r['pid'] for k,r in read(Q/'queue-state.json')['rows'].items() if r['stage']=='running'};os.kill(pid,signal.SIGTERM)
 lock=(Q/'dispatch.lock').open('a');fcntl.flock(lock,fcntl.LOCK_EX)
 try:
  queue=read(Q/'queue-state.json');jobs=read(Q/'comparison-jobs.json');overrides=read(Q/'control/run-root-overrides.json');selected=[]
  for key in ['335','341']:
   row=queue['rows'][key];job=jobs[int(key)]
   if row['stage']!='engineering_failure':continue
   assert job['method']=='asm' and job['benchmark']=='webarena_verified' and job['task'] in ['407','636']
   root=pathlib.Path(row['execution_release']);directory=root/'environments/webarena_verified/asm/runs/asm'/job['task'];result=directory/'result.json'
   proof=dict(time=time.time(),job=job,prior_queue_record=row,original_directory=str(directory),original_result_sha256=hashlib.sha256(result.read_bytes()).hexdigest() if result.exists() else None,reason='Two exact zero-model site/navigation/GUI preflights passed under validated Web r3 and private IPAM',original_budget_unchanged=True,no_task_hints=True)
   save(Q/'engineering-repair-history/reddit504-r7'/(key+'.json'),proof)
   queue['rows'][key]=dict(stage='pending',engineering_repair_revision=row.get('engineering_repair_revision'),reddit504_repair=True,previous_failure=proof)
   overrides['/'.join([job['method'],job['benchmark'],job['task']])]=dict(root=str(F),revision='reddit504-r7',validation=str(C/'validated.json'),admitted=time.time());selected.append(key)
  save(Q/'control/run-root-overrides.json',overrides);save(Q/'queue-state.json',queue)
 finally:fcntl.flock(lock,fcntl.LOCK_UN);lock.close()
 clean=dict(os.environ);clean.pop('PYTHONPATH',None);clean.pop('SUZ_PRIVATE_IPAM',None)
 with (Q/'dispatch-ipam-r7.log').open('ab') as log:proc=subprocess.Popen([str(B/'osworld-repair2/.venv/bin/python'),'-u',str(script)],cwd=Q,env=clean,stdin=subprocess.DEVNULL,stdout=log,stderr=log,start_new_session=True)
 save(Q/'dispatch-process.json',dict(pid=proc.pid,script=str(script),time=time.time(),parallel=read(Q/'control/concurrency.json')['max_active'],active_jobs_preserved=len(alive),network_overlay='private-ipam-r7'))
 assert (Q/'STOP').read_text()==pause;(Q/'STOP').unlink();time.sleep(2);assert proc.poll() is None
 save(Q/'control/reddit504-r7-admission.json',dict(completed=True,time=time.time(),selected=selected,scheduler_pid=proc.pid,active_children_before=len(alive),active_children_still_present=sum(pathlib.Path('/proc',str(p)).exists() for p in alive.values()),model_calls=0,original_budget_unchanged=True))
if __name__=='__main__':main()
