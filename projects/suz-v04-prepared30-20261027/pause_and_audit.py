"""User-requested drain: prevent new dispatch, preserve active workers and records."""
import collections,hashlib,json,os,pathlib,time
P=pathlib.Path('/data/share/lizh639');D=P/'gui-deadline600-20261027'
R=P/'suz-semantic-3bench-20261027';M=P/'gui-methods-3x80-20261026/opencua-r1'
def read(p,default=None):
 try:return json.loads(p.read_text())
 except (OSError,ValueError):return {} if default is None else default
def save(p,value):
 tmp=p.with_suffix('.audit.tmp');tmp.write_text(json.dumps(value,ensure_ascii=False,indent=2));tmp.replace(p)
def output(j):
 root=(R if j['method']=='suz' else M)/'environments'/j['benchmark']
 if j['method']!='suz':root=root/j['method']
 return root/('runs/androidworld' if j['benchmark']=='androidworld' else 'runs')/j['method']/j['task']
def identities():
 rows=[]
 for proc in pathlib.Path('/proc').glob('[0-9]*'):
  try:
   if proc.stat().st_uid!=os.getuid():continue
   args=[x.decode() for x in (proc/'cmdline').read_bytes().split(b'\0') if x]
   if any(x in args for x in [str(R/'run_job.py'),str(M/'run_job.py')]):
    rows.append(dict(pid=int(proc.name),script=next(x for x in args if x.endswith('/run_job.py')),job=args[args.index('--job')+1]))
  except (OSError,UnicodeError,ValueError):pass
 return rows
snapshot=read(D/'status.json');before=identities();stops=[]
for root in [D,R,M,P/'opencua-baseline-516-20261026/repair2',P/'opencua-baseline-516-20261026/repair1']:
 if not root.is_dir():continue
 f=root/'STOP';existed=f.exists()
 if not existed:
  with f.open('x') as stream:stream.write('User requested no new scheduling; drain existing workers, 2026-10-27.\n')
 stops.append(dict(path=str(f),already_existed=existed))
audit_root=D/'drain-20261027';audit_root.mkdir(exist_ok=True)
pause=dict(time=time.time(),authorization='User requested no deployment, no new scheduling; active runs may finish',
 stop_files=stops,active_worker_identities=before,active_snapshot=snapshot.get('active',[]),
 started_count=len(read(D/'queue-state.json').get('started',[])),model_calls=0,signals_sent=0)
if not (audit_root/'pause.json').exists():save(audit_root/'pause.json',pause)
jobs=read(D/'jobs.json',[]);state=read(D/'queue-state.json');rows=[];statuses=collections.Counter();issues=[]
for i,j in enumerate(jobs):
 out=output(j);result=read(out/'result.json');queued=state.get('done',{}).get(str(i))
 if result:
  statuses[(j['method'],j['benchmark'],str(result.get('agent_status')),str(result.get('outcome_kind')))]+=1
 row=dict(index=i,**j,path=str(out),queue_outcome=queued,
  result={k:result.get(k) for k in ['official_score','agent_status','outcome_kind','error','grading_error','elapsed_seconds','duration_seconds','wall_seconds','steps','spent_cny'] if k in result})
 if queued or result:rows.append(row)
 if (queued and queued.get('status')!='completed') or result.get('error') or result.get('grading_error') or result.get('outcome_kind')=='engineering_failure':issues.append(row)
counts=snapshot.get('counts',{});timings={}
for b in ['osworld','webarena_verified','androidworld']:
 tasks=[]
 for row in rows:
  if row['method']!='suz' or row['benchmark']!=b or (row.get('queue_outcome') or {}).get('status')!='completed':continue
  ledger=pathlib.Path(row['path'])/'cost-ledger.jsonl'
  controller=read(pathlib.Path(row['path'])/'controller.json')
  times=[]
  if ledger.exists():
   for line in ledger.read_text().splitlines():
    try:
     event=json.loads(line)
     for key in ['time','timestamp','started_at','finished_at']:
      if isinstance(event.get(key),(int,float)):times.append(event[key])
    except ValueError:pass
  result=read(pathlib.Path(row['path'])/'result.json')
  tasks.append(dict(index=row['index'],task=row['task'],path=row['path'],ledger_span_seconds=max(times)-min(times) if len(times)>1 else None,
   result_keys=sorted(result.keys()),result=result,controller_step=controller.get('step')))
 timings[b]=tasks
report=dict(time=time.time(),counts=counts,pause=pause,issues=issues,
 statuses=[dict(method=k[0],benchmark=k[1],agent_status=k[2],outcome_kind=k[3],count=v) for k,v in statuses.items()],
 finished=len(state.get('done',{})),active=len(identities()),baseline_finished=sum((state.get('done',{}).get(str(i),{}).get('status')=='completed') for i,j in enumerate(jobs) if j['method']!='suz'),
 timing_candidates=timings)
save(audit_root/'audit.json',report);save(audit_root/'task-records.json',rows)
print(json.dumps(dict(pause_file=str(audit_root/'pause.json'),active_before=len(before),counts=counts,issues=issues,statuses=report['statuses']),ensure_ascii=False))
