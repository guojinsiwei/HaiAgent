"""Canonical per-task status; repaired zero-call attempts replace original failures."""
import collections,json,pathlib,sqlite3,time
N=pathlib.Path(__file__).resolve().parent;H=N/'environments/androidworld';T=N/'environments/initialization-r2'
def read(p):
 try:return json.loads(p.read_text())
 except (OSError,ValueError):return {}
records=[];repairs={r['task']:r for r in read(N/'verified-repairs-status.json').get('tasks',[])}
for row in read(H/'task-manifest.json')['tasks']:
 task=row['id'];original=H/'runs/androidworld/suz'/task;fixed=T/'runs/androidworld/suz'/task
 folder=fixed if fixed.exists() else original;result=read(folder/'result.json');worker=read(folder/'worker-status.json');deployment=read(folder/'deployment.json')
 error=result.get('error') or result.get('grading_error') or deployment.get('error');score=result.get('official_score')
 stage=worker.get('stage', 'waiting_for_boot')
 if task in repairs and not fixed.exists():stage=repairs[task]['stage']
 if isinstance(score,(int,float)):stage='scored'
 elif deployment.get('status')=='engineering_failure':stage='engineering_failure'
 records.append(dict(task=task,stage=stage,official_score=score,error=error,agent_status=result.get('agent_status'),
  requests=result.get('model_requests'),accounted_cny=result.get('accounted_cny'),run=str(folder),original=str(original),
  repaired=fixed.exists(),repair=repairs.get(task)))
with sqlite3.connect('file:'+str(N/'accounting/budget.sqlite')+'?mode=ro',uri=True,timeout=10) as db:
 count,spent,reserved=db.execute("select count(*),coalesce(sum(charge),0),sum(case when status='reserved' then 1 else 0 end) from calls").fetchone()
report=dict(time=time.time(),planned=30,launched_original=30,stages=dict(collections.Counter(r['stage'] for r in records)),
 scored=sum(isinstance(r['official_score'],(int,float)) for r in records),passed=sum(isinstance(r['official_score'],(int,float)) and r['official_score']>=1 for r in records),
 all_role_requests=count,cumulative_accounted_cny=spent,unsettled_requests=reserved,total_limit_cny=240,task_limit_cny=8,
 cpu_only=True,gpt_scheduler=False,task_records=records)
(N/'progress-latest.json').write_text(json.dumps(report,ensure_ascii=False,indent=2));print(json.dumps({k:v for k,v in report.items() if k!='task_records'}))
