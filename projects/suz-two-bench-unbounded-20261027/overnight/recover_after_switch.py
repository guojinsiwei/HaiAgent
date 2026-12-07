"""One finite queue repair after verified credential rollover; no inference."""
import argparse,fcntl,hashlib,json,os,pathlib,signal,subprocess,time
P=pathlib.Path('/data/share/lizh639');Q=P/'suz-two-bench-unbounded-20261027';C3=P/'gui-methods-web-r3-20261028';F3=C3/'opencua-r1'
DEADLINE=1793140200.0
def read(p):
 try:return json.loads(p.read_text())
 except (OSError,ValueError):return {}
def save(p,data):
 p.parent.mkdir(parents=True,exist_ok=True);tmp=p.with_name(p.name+'.recovery.tmp');tmp.write_text(json.dumps(data,indent=2));tmp.replace(p)
def select(rows,switched_at,web_validated):
 selected=[]
 for key,row in rows.items():
  if row.get('stage')!='engineering_failure':continue
  quota='HTTP 429' in str(row.get('error',''))+' '+str(row.get('status','')) and row.get('finished',0)<=switched_at
  web=web_validated and key in ('285','328')
  if (quota or web) and row.get('recovered_api_rollover') is not True:selected.append((key,'web-r3' if web else 'api-quota-rollover'))
 return selected
def main():
 parser=argparse.ArgumentParser();parser.add_argument('--dry-run',action='store_true');args=parser.parse_args()
 if args.dry_run:
  print(json.dumps({'selected':select(read(Q/'queue-state.json')['rows'],float('inf'),read(C3/'validated.json').get('passed') is True),'mutations':False}));return
 lock=(Q/'control/rollover-recovery.lock').open('a');fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
 while time.time()<DEADLINE:
  switched=read(Q/'control/overnight-api-switch.json')
  if switched.get('switched') and not (Q/'control/provider-hold.json').exists():break
  time.sleep(2)
 else:return
 record=Q/'control/rollover-recovery.json'
 if read(record).get('completed'):return
 selected=select(read(Q/'queue-state.json')['rows'],switched['time'],read(C3/'validated.json').get('passed') is True)
 if not selected:
  save(record,dict(completed=True,selected=[],time=time.time()));return
 old=read(Q/'dispatch-process.json');pid=old['pid'];procpath=pathlib.Path('/proc',str(pid),'cmdline')
 assert procpath.exists() and str(Q/'dispatch_two_bench.py').encode() in procpath.read_bytes(), 'Scheduler identity mismatch'
 assert not (Q/'STOP').exists(),'Do not override an existing dispatch stop'
 pause_text='temporary API rollover recovery admission; active tasks continue'
 (Q/'STOP').write_text(pause_text)
 # Allow the current dispatch cycle to persist all newly spawned child PIDs.
 time.sleep(20)
 state=read(Q/'queue-state.json');alive_before={k:r['pid'] for k,r in state['rows'].items() if r.get('stage')=='running'}
 # Only the scheduler receives SIGTERM; every child session remains untouched.
 os.kill(pid,signal.SIGTERM)
 dispatch_lock=(Q/'dispatch.lock').open('a')
 limit=time.monotonic()+30
 while True:
  try:fcntl.flock(dispatch_lock,fcntl.LOCK_EX|fcntl.LOCK_NB);break
  except BlockingIOError:
   if time.monotonic()>limit:raise RuntimeError('Scheduler lock not released')
   time.sleep(.2)
 try:
  state=read(Q/'queue-state.json');jobs=read(Q/'comparison-jobs.json');overrides=read(Q/'control/run-root-overrides.json');admitted=[]
  for key,kind in select(state['rows'],switched['time'],read(C3/'validated.json').get('passed') is True):
   row=state['rows'][key];job=jobs[int(key)]
   root=pathlib.Path(row['execution_release']);method=job['method'];bench=job['benchmark'];task=job['task']
   output=root/'environments'/bench/'runs'/method/task if method=='suz' else root/'environments'/bench/method/'runs'/method/task
   result=output/'result.json'
   proof=dict(time=time.time(),job=job,prior_queue_record=row,original_directory=str(output),original_result_sha256=hashlib.sha256(result.read_bytes()).hexdigest() if result.exists() else None,reason=kind,original_budget_unchanged=True,no_task_hints=True)
   save(Q/'engineering-repair-history/api-rollover-r1'/(key+'.json'),proof)
   state['rows'][key]=dict(stage='pending',recovered_api_rollover=True,engineering_repair_revision=row.get('engineering_repair_revision'),previous_failure=proof)
   if kind=='web-r3':overrides['/'.join([method,bench,task])]=dict(root=str(F3),revision='web-r3',validation=str(C3/'validated.json'),admitted=time.time())
   admitted.append(dict(key=key,reason=kind))
  save(Q/'control/run-root-overrides.json',overrides);save(Q/'queue-state.json',state)
 finally:
  fcntl.flock(dispatch_lock,fcntl.LOCK_UN);dispatch_lock.close()
 python=P/'opencua-baseline-516-20261026/osworld-repair2/.venv/bin/python'
 with (Q/'dispatch.log').open('ab') as log:
  proc=subprocess.Popen([str(python),'-u',str(Q/'dispatch_two_bench.py')],cwd=Q,stdin=subprocess.DEVNULL,stdout=log,stderr=log,start_new_session=True)
 if (Q/'STOP').read_text()==pause_text:(Q/'STOP').unlink()
 save(Q/'dispatch-process.json',dict(pid=proc.pid,time=time.time(),active_jobs_preserved=len(alive_before),parallel=read(Q/'control/concurrency.json')['max_active'],repair_requires_validation=True))
 time.sleep(2)
 assert proc.poll() is None,'Scheduler did not survive adoption'
 save(record,dict(completed=True,time=time.time(),selected=admitted,previous_scheduler=pid,scheduler_pid=proc.pid,active_children_before=len(alive_before),active_children_still_present=sum(pathlib.Path('/proc',str(p)).exists() for p in alive_before.values()),original_budget_unchanged=True,model_calls=0))
 print(json.dumps(read(record)))
if __name__=='__main__':main()
