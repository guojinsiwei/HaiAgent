"""Finite CPU-only four-method queue and disk-safe result snapshots; no GPT scheduler."""
import collections,fcntl,hashlib,json,math,os,pathlib,shutil,subprocess,sys,time
R=pathlib.Path('/data/share/lizh639/suz-semantic-3bench-20261027')
M=R.parent/'gui-methods-3x80-20261026/opencua-r1';B=R.parent/'opencua-baseline-516-20261026'
D=pathlib.Path(__file__).resolve().parent
CAP={'osworld':24,'webarena_verified':12,'androidworld':12};TOTAL=48
def read(p,default=None):
 try:return json.loads(p.read_text())
 except (OSError,ValueError):return {} if default is None else default
def save(p,v):
 t=p.with_suffix('.deadline.tmp');t.write_text(json.dumps(v,indent=2));t.replace(p)
def identity(pid):
 try:
  p=pathlib.Path('/proc')/str(pid);fields=(p/'stat').read_text().rsplit(')',1)[1].split()
  if fields[0] in ['Z','X']:return None
  return {'start_ticks':int(fields[19]),'args':[x.decode() for x in (p/'cmdline').read_bytes().split(b'\0') if x]}
 except (OSError,UnicodeError):return None
def output(j):
 root=(R if j['method']=='suz' else M)/'environments'/j['benchmark']
 if j['method']!='suz':root=root/j['method']
 if j['benchmark']=='androidworld':return root/'runs/androidworld'/j['method']/j['task']
 return root/'runs'/j['method']/j['task']
def outcome(j):
 p=output(j);r=read(p/'result.json');e=r.get('error') or r.get('grading_error');score=r.get('official_score')
 if not e and any(x in str(r.get('agent_status','')).lower() for x in ['model transport failed','database is locked','readonly database']):e=r['agent_status']
 if isinstance(score,(float,int)) and math.isfinite(score) and e and 'SchemaError:' in str(e):
  # A model memory/protocol failure is distinct from an unavailable environment.
  # Preserve the benchmark's real final-state score and the exit warning together.
  save(p/'outcome-classification.json',dict(official_score=score,method_protocol_warning=e,original_result_preserved=True,extra_model_calls=0))
  return 'completed',score
 if isinstance(score,(float,int)) and math.isfinite(score) and not e:return 'completed',score
 d=read(p/'worker-status.json');d.update(read(p/'deployment.json'))
 return 'engineering_failure',e or d.get('error') or 'No valid official result'
def retry_unambiguous_startup(i,j,state,value):
 prior=state.setdefault('retries',{}).get(str(i),0)
 p=output(j)
 startup=any(x in str(value) for x in ['CPU VM failed three consecutive decoded screenshot checks','CPU emulator startup timeout','Environment admission wait exceeded'])
 ipc='Isolated method service response timeout' in str(value) and (D/'ipc-repair-verified.json').exists()
 frontend=(D/'reddit-site-repair-verified.json').exists() and ('reddit real HTTP readiness failed before model calls' in str(value) or 'Reddit login frontend not ready' in str(value) or ('get_by_label' in str(value) and 'Username' in str(value)))
 stale='Stale or missing preflight gate' in str(value) and (D/'ipc-readiness-updated.json').exists()
 accounting_manifest='release source hash mismatch: python/shared_budget.py' in str(value) and (D/'accounting-manifests-verified.json').exists() and not (p/'cost-ledger.jsonl').exists()
 serial_startup=startup and (D/'serial-startup-repair-verified.json').exists() and not (p/'cost-ledger.jsonl').exists()
 permission='PermissionError:' in str(value) and 'budget.sqlite.writer-queue' in str(value) and (D/'queue-permission-repair-verified.json').exists() and not (p/'cost-ledger.jsonl').exists()
 office=i==196 and 'PackageNotFoundError:' in str(value) and (D/'office-read-repair-verified.json').exists()
 accounting='Accounting writer admission exceeded 180 seconds' in str(value) and (D/'accounting-repair-verified.json').exists()
 docker_transport='UnixHTTPConnectionPool' in str(value) and (D/'docker-repair-verified.json').exists() and not (p/'cost-ledger.jsonl').exists()
 if not startup and not ipc and not frontend and not stale and not accounting and not docker_transport and not accounting_manifest and not permission and not office:return False
 # A separately repaired Docker admission failure may follow the first boot
 # retry. Permit one additional clean attempt, always without prior model calls.
 if prior>=1 and not (prior==1 and (docker_transport or accounting_manifest or serial_startup or permission)):return False
 if (startup or frontend or stale) and (p/'cost-ledger.jsonl').exists():return False
 if ipc or accounting or office:
  # Do not replay while an old method service can still send requests.
  for proc in pathlib.Path('/proc').glob('[0-9]*/cmdline'):
   try:args=proc.read_bytes().split(b'\0')
   except OSError:continue
   if str(M/'method_service.py').encode() in args and str(p).encode() in args:return False
  import sqlite3
  accounting_root=R if j['method']=='suz' else M.parent
  db=sqlite3.connect('file:'+str(accounting_root/'accounting/budget.sqlite')+'?mode=ro',uri=True,timeout=10)
  spent=db.execute('select coalesce(sum(charge),0) from calls where bucket=?',(j['benchmark']+'/'+j['method']+'/'+j['task'],)).fetchone()[0];db.close()
  if spent+.846>8:return False
 target=D/'engineering-attempts'/j['method']/j['benchmark']/j['task']/('startup-'+str(time.time_ns()));target.parent.mkdir(parents=True,exist_ok=True)
 try:p.rename(target)
 except OSError as exc:
  save(D/('retry-held-'+str(i)+'.json'),dict(error=type(exc).__name__,reason='Original records cannot be safely moved'));return False
 if j['method']!='suz':
  console=M/'logs'/(str(j['source_job']).zfill(3)+'-0-service.log')
  if console.exists():shutil.copy2(console,target/'method-service-console.log')
 save(target/'retry-provenance.json',dict(reason=str(value),no_model_calls_in_failed_attempt=not (target/'cost-ledger.jsonl').exists(),cumulative_budget_unchanged=True,no_task_hints=True,repaired_ipc_before_retry=ipc,repaired_frontend_before_retry=frontend,repaired_accounting_before_retry=accounting,repaired_docker_before_retry=docker_transport,serial_startup_before_retry=serial_startup,repaired_queue_permissions=permission,repaired_office_read=office,updated_readiness_before_retry=stale,time=time.time()))
 state['retries'][str(i)]=prior+1;state['started']=[x for x in state['started'] if x!=i];state['done'].pop(str(i),None);return True
def allowed(j):
 root=R if j['method']=='suz' else M;g=read(root/'gates'/(j['benchmark']+'.json'))
 holds=read(D/'site-holds.json')
 if any(site in holds for site in j.get('sites',[])):return False
 if (D/('provider-hold-'+('suz' if j['method']=='suz' else 'baselines')+'.json')).exists():return False
 return bool(g.get('passed')) and (j['method']!='suz' or g.get('release_sha256')==hashlib.sha256((R/'release-lock.json').read_bytes()).hexdigest())
def refresh_suz_web_gate():
 # A real preflight already in flight may publish its original release hash.
 # Only capacity changed during this controlled handoff; preserve the actual receipt.
 gate=read(R/'gates/webarena_verified.json');current=hashlib.sha256((R/'release-lock.json').read_bytes()).hexdigest()
 if gate.get('passed') and gate.get('release_sha256')==current:return
 ev=read(R/'evaluation-cohort-v2.json');task=ev['new_tasks']['webarena_verified'][0]['id']
 receipt=R/'environments/webarena_verified/preflights'/task/'deployment.json';actual=read(receipt)
 if actual.get('stage')=='preflight_passed' and actual.get('model_calls')==0:
  save(R/'gates/webarena_verified.json',dict(passed=True,benchmark='webarena_verified',release_sha256=current,model_calls=0,actual_environment_receipt=str(receipt),capacity_only_compatibility=str(D/'capacity-compatibility.json'),time=time.time()))
def refresh_reddit_site():
 holds=read(D/'site-holds.json')
 if 'reddit' not in holds:return
 p=R/'environments/webarena_verified/preflights/407';actual=read(p/'deployment.json');worker=read(p/'worker-status.json');proof=read(p/'preflight.json');http=read(p/'reddit-http-readiness.json')
 if actual.get('stage')=='preflight_passed' and actual.get('model_calls')==0 and worker.get('stage')=='preflight_passed' and proof.get('passed') and http.get('passed'):
  save(D/'reddit-site-repair-verified.json',dict(time=time.time(),actual_gui_preflight=str(p),http_readiness=http,model_calls=0,method_code_unchanged=True))
  del holds['reddit'];save(D/'site-holds.json',holds)
def command(j):
 root=R if j['method']=='suz' else M
 py=B/'osworld-repair2/.venv/bin/python' if j['method']=='suz' else B/'webarena_verified/.venv/bin/python' if j['benchmark']=='webarena_verified' else M.parent/'.venv/bin/python'
 env=dict(os.environ,CUDA_VISIBLE_DEVICES='',NVIDIA_VISIBLE_DEVICES='void',OPENBLAS_NUM_THREADS='1',OMP_NUM_THREADS='1')
 if j['method']!='suz':env['PYTHONPATH']=str(M)+':'+str(B/'osworld-repair1/.venv/lib/python3.12/site-packages')
 return [str(py),'-u',str(root/'run_job.py'),'--job',str(j['source_job'])],env,root
def summary(jobs,state,active):
 counts={}
 for method in ['suz','vlaa_gui','asm','agent_s1_fixed']:
  counts[method]={}
  for b in CAP:
   ids=[i for i,j in enumerate(jobs) if j['method']==method and j['benchmark']==b]
   good=[i for i in ids if str(i) in state['done'] and state['done'][str(i)]['status']=='completed']
   bad=[i for i in ids if str(i) in state['done'] and state['done'][str(i)]['status']!='completed']
   counts[method][b]=dict(planned=50,completed=len(good),passed=sum(state['done'][str(i)]['value']>=1 for i in good),engineering=len(bad),running=sum(i in active for i in ids),pending=sum(i not in state['started'] for i in ids))
 return counts
def main():
 lock=(D/'dispatch.lock').open('a');fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
 jobs=read(D/'jobs.json');assert len(jobs)==600
 state=read(D/'queue-state.json');active={int(i):r for i,r in state.pop('adopt_active',{}).items()};handles={}
 for i,r in active.items():
  p=identity(r['pid']);assert not p or p['start_ticks']==r['start_ticks']
 probes=read(D/'preflights.json').get('probes',[]);deadline=read(D/'experiment.json')['report_deadline_epoch']
 methods=['suz','vlaa_gui','asm','agent_s1_fixed'];turn=0;deadline_written=False
 while True:
  refresh_suz_web_gate()
  refresh_reddit_site()
  # Imported scores must retain the same engineering classification as fresh
  # outcomes. A transport stop is not a normal algorithmic failure.
  for key,old in list(state['done'].items()):
   if old.get('status')!='completed' or old.get('source')!='preserved_original':continue
   i=int(key);status,value=outcome(jobs[i])
   if status=='engineering_failure':
    directory=D/'classification-audit';directory.mkdir(exist_ok=True)
    save(directory/(key+'.json'),dict(time=time.time(),original_queue_record=old,task=jobs[i],new_status=status,reason=value,original_result_preserved=True,extra_model_calls=0))
    state['done'][key]=dict(status=status,value=value,source='engineering_reclassified_from_import',finished=time.time())
  for i,r in list(active.items()):
   p=identity(r['pid'])
   if p and p['start_ticks']==r['start_ticks']:continue
   try:os.waitpid(r['pid'],os.WNOHANG)
   except ChildProcessError:pass
   if i in handles:handles.pop(i).close()
   status,value=outcome(jobs[i]);state['done'][str(i)]=dict(status=status,value=value,finished=time.time());del active[i]
   if status=='engineering_failure':
    p=output(jobs[i]);error=read(p/'transport-error.json')
    if error.get('status') in [401,402,403]:save(D/('provider-hold-'+('suz' if jobs[i]['method']=='suz' else 'baselines')+'.json'),dict(reason='Provider authentication or credit rejected; new calls paused',http_status=error['status'],task=jobs[i]['task'],time=time.time()))
    retry_unambiguous_startup(i,jobs[i],state,value)
   state['adopt_active']={str(k):v for k,v in active.items()}
   save(D/'queue-state.json',state)
  # Apply a validated repair to earlier engineering failures, once per task.
  for key,row in list(state['done'].items()):
   i=int(key)
   if row['status']=='engineering_failure' and i not in active:
    retry_unambiguous_startup(i,jobs[i],state,row['value'])
  # Source-specific checks remain mandatory, and a failure affects one job only.
  mem=next(int(l.split()[1]) for l in pathlib.Path('/proc/meminfo').read_text().splitlines() if l.startswith('MemAvailable:'))/1024**2
  disk=shutil.disk_usage(D).free/1024**3
  own=collections.Counter(jobs[i]['benchmark'] for i in active)
  bymethod=collections.Counter(jobs[i]['method'] for i in active)
  if not (D/'STOP').exists() and mem>24 and disk>30:
   order=sorted(methods,key=lambda method:(bymethod[method],(methods.index(method)-turn)%4));turn=(turn+1)%4
   while len(active)<TOTAL and mem>24:
    candidate=None
    for method in order:
     for b in sorted(CAP,key=lambda b:own[b]/CAP[b]):
      if own[b]>=CAP[b]:continue
      choices=[i for i,j in enumerate(jobs) if j['method']==method and j['benchmark']==b and i not in state['started'] and allowed(j)]
      if choices:candidate=choices[0];break
     if candidate is not None:break
    if candidate is None:break
    i=candidate;j=jobs[i];cmd,env,cwd=command(j);log=(D/'logs'/(str(i)+'.log')).open('a')
    state['started'].append(i);save(D/'queue-state.json',state)
    p=subprocess.Popen(cmd,cwd=cwd,env=env,stdout=log,stderr=log,start_new_session=True);meta=identity(p.pid)
    active[i]=dict(pid=p.pid,start_ticks=meta['start_ticks'],source_job=j['source_job'],method=j['method'],benchmark=j['benchmark'],task=j['task']);handles[i]=log
    state['adopt_active']={str(k):v for k,v in active.items()};save(D/'queue-state.json',state)
    own[j['benchmark']]+=1;bymethod[j['method']]+=1;mem-=5
    order=sorted(methods,key=lambda method:(bymethod[method],(methods.index(method)-turn)%4))
  progress=summary(jobs,state,active)
  governor=read(D/'cold-start-governor-status.json')
  held=governor.get('held_idle_slots',[]) if time.time()-governor.get('time',0)<10 else []
  result=dict(time=time.time(),pid=os.getpid(),planned=600,finished=len(state['done']),active=[dict(job=i,**r) for i,r in active.items()],counts=progress,limits=CAP,max_active=TOTAL,cold_start_slots=6-len(held),cold_start_target=governor.get('cold_start_target',6),memory_available_gib=round(mem,1),free_disk_gib=round(disk,1),deadline_epoch=deadline,deadline_advisory=True,site_holds=read(D/'site-holds.json'),retried_tasks=len(state.get('retries',{})),cpu_only=True,gpt_scheduler=False)
  save(D/'status.json',result)
  state['adopt_active']={str(k):v for k,v in active.items()};save(D/'queue-state.json',state)
  # Preserve valid results at a fixed wall-clock deadline without another model call.
  if time.time()>=deadline and not deadline_written:
   save(D/'report-at-1900.json',result);deadline_written=True
  if len(state['done'])==600:save(D/'final-results.json',result);break
  if not active and (D/'STOP').exists():break
  if (D/'RELOAD').exists():
   (D/'RELOAD').unlink();lock.close();os.execv(sys.executable,[sys.executable,'-u',str(D/'dispatch.py')])
  time.sleep(10)
if __name__=='__main__':main()
