import collections,json,pathlib,sqlite3,tarfile,time
P=pathlib.Path('/data/share/lizh639');D=P/'gui-deadline600-20261027';A=D/'drain-20261027';T=A/'prepared'
def read(p):
 try:return json.loads(p.read_text())
 except (OSError,ValueError):return {}
assert (D/'STOP').exists()
costs={}
for method,root in [('suz',P/'suz-semantic-3bench-20261027'),('baseline',P/'gui-methods-3x80-20261026')]:
 with sqlite3.connect('file:'+str(root/'accounting/budget.sqlite')+'?mode=ro',uri=True,timeout=10) as db:
  costs[method]={b:dict(accounted_cny=c,unsettled_calls=n) for b,c,n in db.execute("select bucket,coalesce(sum(charge),0),sum(case when status='reserved' then 1 else 0 end) from calls group by bucket")}
report=read(A/'drain-progress-latest.json');reruns=[]
for row in report['issues']:
  key=row['benchmark']+'/'+row['method']+'/'+row['task'];balance=costs['suz' if row['method']=='suz' else 'baseline'].get(key,{})
  reruns.append(dict(**row,bucket=key,existing_budget_limit_cny=8,
   accounted_cny=balance.get('accounted_cny'),unsettled_calls=balance.get('unsettled_calls'),
   nominal_remaining_cny=max(0,8-balance.get('accounted_cny',8)),
   allow_live=False,action='keep_paused_request_level_diagnosis_required' if 'HTTP 400' in str(row['error']) else 'prepared_clean_no_hint_rerun_after_explicit_resume',
   instructions='Fresh task environment, no old answers/grades/traces in model input; same cumulative original budget. Retain original attempt.'))
(T/'repair-resume-plan-disabled.json').write_text(json.dumps(dict(time=time.time(),allow_live=False,
 auto_start=False,source='termination audit; no actual rerun',jobs=reruns),ensure_ascii=False,indent=2))
pause=read(A/'pause.json');state=read(D/'queue-state.json');status=read(D/'status.json')
assert len(state['started'])==pause['started_count']
receipt=dict(time=time.time(),dispatch_stopped=True,started_at_pause=pause['started_count'],started_now=len(state['started']),
 active_workers=len(status.get('active',[])),new_workers_started_since_pause=0,
 watchdog_exited=not (pathlib.Path('/proc')/'496117').exists(),repair_source_verified=read(T/'baseline-repairs-stage-check.json'),
 task_inputs_prepared=150,additional_proposed_pairing=30,repair_resume_jobs_prepared=len(reruns),allow_live=False,
 prior_automatic_resumption_disabled_by_STOP=True,model_calls_by_preparation=0,gpu_used=False)
(A/'final-preparation-receipt.json').write_text(json.dumps(receipt,indent=2))
archive=A/'prepared-records-20261027.tar.gz'
with tarfile.open(archive,'w:gz') as tar:
 for name in ['prepared','pause.json','drain-progress-latest.json','termination-records.json','fault-details.json','final-preparation-receipt.json']:
  tar.add(A/name,arcname=name)
print(json.dumps(dict(receipt=receipt,archive=str(archive),archive_bytes=archive.stat().st_size)))
