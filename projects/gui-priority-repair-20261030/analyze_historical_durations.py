"""Read-only duration audit for this matched 50+50 GUI cohort."""
from pathlib import Path
import collections,datetime,json,math,time
P=Path('/data/share/lizh639');D=P/'gui-priority-repair-20261030'
def read(p):
 try:return json.loads(p.read_text())
 except (OSError,ValueError):return {}
audit=read(P/'five-method-score-audit-20261030-133934/rows-final.json');state=read(D/'queue-state.json');current=read(D/'comparison.json')
cohort={(r['method'],r['benchmark'],r['task']) for r in audit};roots=collections.defaultdict(set);sources={}
def add(method,b,task,out):
 if (method,b,task) not in cohort:return
 out=Path(out)
 if str(out) in ('None','.'):return
 sources[(method,b,task,str(out.resolve()))]=out
 text=str(out)
 if '/environments/' in text:roots[method].add(Path(text.split('/environments/')[0]))
for r in audit+current.get('rows',[]):
 if r.get('source') and r['source']!='None':add(r['method'],r['benchmark'],r['task'],r['source'])
for j in state['jobs']:
 add(j['method'],j['benchmark'],j['task'],j['output'])
 for key in ['previous_attempt','previous_form_attempt','previous_budget_attempt']:
  x=j.get(key,{})
  if x.get('output'):add(j['method'],j['benchmark'],j['task'],x['output'])
for name in ['kam-matched100-20261029','kam-repair-run-20261029','kam-stability-rollout-20261029','kam-yz-engineering-rerun-20261029','kam-yz-login-repair-20261030','yz-priority-repair-20261030','yz-form-repair-20261030','yz-frame-repair-20261030']:roots['YZ'].add(P/name)
for method,group in roots.items():
 arm='suz' if method=='YZ' else 'opencua_baseline' if method=='bare' else method
 for root in list(group):
  for m,b,task in cohort:
   if m!=method:continue
   env=root/'environments'/b
   if method not in ['YZ','bare']:env/=arm
   add(method,b,task,env/'runs'/arm/task)
live_outputs=set()
for proc in Path('/proc').iterdir():
 if not proc.name.isdigit():continue
 try:
  fields=(proc/'stat').read_text().rsplit(')',1)[1].split()
  if fields[0] in ('Z','X'):continue
  args=(proc/'cmdline').read_bytes().decode(errors='replace').split('\0');paths=[a for a in args if a.startswith(str(P)+'/') and a.endswith('/run_job.py')]
  if not paths or '--job' not in args:continue
  root=Path(paths[0]).parent;j=read(root/'jobs.json')[int(args[args.index('--job')+1])];arm=j.get('arm','opencua_baseline' if 'opencua-matched' in root.name else 'suz');env=root/'environments'/j['benchmark']
  if 'methods-' in str(root):env/=arm
  live_outputs.add(str((env/'runs'/arm/j['task']).resolve()))
 except (OSError,ValueError,TypeError,KeyError,IndexError):pass
attempts=[];missing=[]
print('Historical result locations to check:',len(sources),flush=True)
for (method,b,task,resolved),out in sources.items():
 result=read(out/'result.json')
 if not result or resolved in live_outputs:continue
 worker=read(out/'worker-status.json') if b=='osworld' else {};deployment=read(out/'deployment.json') if b=='webarena_verified' else {};score=result.get('official_score')
 start=deployment.get('started') if b=='webarena_verified' else worker.get('started')
 end=deployment.get('finished') if b=='webarena_verified' else worker.get('updated')
 duration=end-start if isinstance(start,(float,int)) and isinstance(end,(float,int)) and end>=start else None
 solver=result.get('wall_seconds')
 if solver is None and duration is None:solver=read(out/'execution.json').get('wall_seconds')
 if duration is None and isinstance(solver,(float,int)) and solver>=0:duration=solver;basis='solver_only_fallback'
 else:basis='start_to_end'
 if duration is None:missing.append(dict(method=method,task=task,source=str(out)));continue
 status=str(result.get('agent_status','')).lower();error=result.get('error') or result.get('grading_error');outcome=result.get('outcome_kind','')
 if score==1:category='success'
 elif any(x in status for x in ['budget','reserve next','reserve request']):category='budget_stop'
 elif any(x in status for x in ['wall-time limit','outer_worker_timeout','time limit']):category='time_limit'
 elif error or outcome=='engineering_failure' or not isinstance(score,(int,float)) or any(x in status for x in ['transport failed','database is locked','readonly database']):category='engineering_stop'
 else:category='normal_failure'
 attempts.append(dict(method=method,benchmark=b,task=task,source=str(out),seconds=duration,solver_seconds=solver,basis=basis,category=category,score=score,finished=end))
 if len(attempts)%100==0:print('Completed attempts read:',len(attempts),flush=True)
def summarize(rows):
 long=[r for r in rows if r['seconds']>7200];normal=[r for r in rows if r['category'] in ['success','normal_failure']];normal_long=[r for r in normal if r['seconds']>7200]
 return dict(ended_attempts=len(rows),over_2h=len(long),over_2h_pct=round(100*len(long)/len(rows),2) if rows else None,over_2h_outcomes=dict(collections.Counter(r['category'] for r in long)),
  normal_ended=len(normal),normal_over_2h=len(normal_long),normal_long_success=sum(r['category']=='success' for r in normal_long),
  successes=sum(r['category']=='success' for r in rows),successes_over_2h=sum(r['category']=='success' and r['seconds']>7200 for r in rows),
  solver_over_2h=sum(isinstance(r['solver_seconds'],(float,int)) and r['solver_seconds']>7200 for r in rows),fallback_timers=sum(r['basis']!='start_to_end' for r in rows))
latest={}
for r in attempts:
 key=(r['method'],r['benchmark'],r['task']);old=latest.get(key)
 if old is None or (r.get('finished') or 0)>(old.get('finished') or 0):latest[key]=r
summary={m:summarize([r for r in attempts if r['method']==m]) for m in ['YZ','vlaa_gui','asm','agent_s1_fixed','bare']}
value=dict(time_cn=datetime.datetime.now(datetime.timezone(datetime.timedelta(hours=8))).isoformat(),scope='Matched 50 OSWorld + 50 WebArena tasks per method; all reachable completed attempts, no running attempts',
 total=summarize(attempts),by_method=summary,latest_ended_per_task=summarize(list(latest.values())),latest_by_method={m:summarize([r for r in latest.values() if r['method']==m]) for m in summary},
 missing_timers=missing,long_successes=sorted([r for r in attempts if r['category']=='success' and r['seconds']>7200],key=lambda r:r['seconds'],reverse=True),attempts=attempts)
(D/'historical-duration-audit.json').write_text(json.dumps(value,ensure_ascii=False,indent=2))
print(json.dumps({k:v for k,v in value.items() if k not in ['attempts','long_successes']},ensure_ascii=False),flush=True)
print('LONG_SUCCESSES',json.dumps([dict(method=r['method'],benchmark=r['benchmark'],task=r['task'],hours=round(r['seconds']/3600,2),solver_hours=round(r['solver_seconds']/3600,2) if isinstance(r['solver_seconds'],(int,float)) else None) for r in value['long_successes']],ensure_ascii=False),flush=True)
