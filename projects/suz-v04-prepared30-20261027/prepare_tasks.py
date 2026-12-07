"""Freeze task inputs and paired-history pointers only; never launch a worker."""
import collections,hashlib,json,pathlib,shutil,statistics,time
P=pathlib.Path('/data/share/lizh639');D=P/'gui-deadline600-20261027';R=P/'suz-semantic-3bench-20261027'
A=D/'drain-20261027';T=A/'prepared';T.mkdir(exist_ok=True)
def read(p):
 try:return json.loads(p.read_text())
 except (OSError,ValueError):return {}
def save(p,data):p.parent.mkdir(parents=True,exist_ok=True);p.write_text(json.dumps(data,ensure_ascii=False,indent=2))
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
assert (D/'STOP').exists(),'Preparation requires dispatch to remain stopped'
audit=read(A/'audit.json');jobs=read(D/'jobs.json');state=read(D/'queue-state.json');status=read(D/'status.json')
pause=read(A/'pause.json');assert len(state['started'])==pause['started_count'],'New task started after user pause'
cohorts={};pairs=[];timings={}
for b in ['osworld','webarena_verified','androidworld']:
 root=R/'environments'/b;manifest=read(root/'task-manifest.json');index={x['id']:x for x in manifest['tasks']}
 selected=[j for j in jobs if j['method']=='suz' and j['benchmark']==b];assert len(selected)==50
 rows=[]
 for j in selected:
  row=index[j['task']];source=root/row['path'];dest=T/'cohorts'/b/row['path'];dest.parent.mkdir(parents=True,exist_ok=True)
  digest=sha(source);shutil.copy2(source,dest);assert sha(dest)==digest
  rows.append(dict(id=j['task'],path=row['path'],sha256=digest,stratum=row.get('stratum'),source=str(source),
   source_job=j['source_job'],historical_result=str(root/('runs/androidworld' if b=='androidworld' else 'runs')/'suz'/j['task']/'result.json')))
 cohorts[b]=dict(tasks=rows,task_count=len(rows),input_only=True,no_answers_or_traces_supplied_to_models=True)
 save(T/'cohorts'/b/'manifest.json',cohorts[b])
 durations=[x['result']['wall_seconds'] for x in audit['timing_candidates'][b] if isinstance(x['result'].get('wall_seconds'),(int,float))]
 timings[b]=dict(n=len(durations),median_wall_seconds=statistics.median(durations),mean_wall_seconds=statistics.mean(durations))
fastest=min(timings,key=lambda b:timings[b]['median_wall_seconds']);seed='suz-v04-paired30-20261027-v1'
chosen=sorted(cohorts[fastest]['tasks'],key=lambda x:hashlib.sha256((seed+'\0'+x['id']).encode()).hexdigest())[:30]
assert all(read(pathlib.Path(x['historical_result'])) for x in chosen),'Every proposed task must have an old-version result'
save(T/'SUZ-v04-30-proposed.json',dict(benchmark=fastest,tasks=chosen,seed=seed,
 selection='Choose benchmark by historical cohort median runtime; choose tasks by fixed SHA256 ordering without reading scores',
 status='prepared_not_authorized_to_start',allow_live=False,total_budget_cny=0,model='glm-5.3-flash',
 version='0.4.0',cpu_only=True,old_results_isolated_from_model_context=True))
for b,c in cohorts.items():
 for row in c['tasks']:
  old=read(pathlib.Path(row['historical_result']));pairs.append(dict(benchmark=b,task=row['id'],
   official_score=old.get('official_score'),agent_status=old.get('agent_status'),result_path=row['historical_result']))
save(T/'paired-history-for-analysis-only.json',pairs)
pending=[dict(index=i,**j) for i,j in enumerate(jobs) if i not in state['started']]
save(T/'paused-not-started-jobs.json',pending)
summary=dict(time=time.time(),cpu_only=True,model_calls=0,deployed=False,new_workers_started=0,
 dispatch_stopped=True,started_at_pause=pause['started_count'],started_now=len(state['started']),
 cohorts={b:dict(count=c['task_count'],manifest_sha256=sha(T/'cohorts'/b/'manifest.json')) for b,c in cohorts.items()},
 proposed_fastest_benchmark=fastest,timing_basis=timings,proposed_paired_tasks=30,
 pending_jobs_by_method_benchmark=[dict(method=k[0],benchmark=k[1],count=v) for k,v in collections.Counter((j['method'],j['benchmark']) for j in pending).items()],
 existing_running=len(status.get('active',[])),new_budget_authorization=False)
save(T/'preparation-summary.json',summary)
print(json.dumps(summary,ensure_ascii=False))
