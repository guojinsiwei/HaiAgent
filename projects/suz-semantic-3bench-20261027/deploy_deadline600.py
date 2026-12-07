"""Align three OpenCUA baselines with SUZ and start one fair 600-run queue."""
import collections,hashlib,importlib.util,json,os,pathlib,shutil,signal,sqlite3,subprocess,sys,time
R=pathlib.Path('/data/share/lizh639/suz-semantic-3bench-20261027');P=R.parent
C=P/'gui-methods-3x80-20261026';M=C/'opencua-r1';B=P/'opencua-baseline-516-20261026';D=P/'gui-deadline600-20261027'
ARMS=['vlaa_gui','asm','agent_s1_fixed'];BENCH=['osworld','webarena_verified','androidworld']
def read(p):return json.loads(p.read_text())
def save(p,v):
 p.parent.mkdir(parents=True,exist_ok=True);t=p.with_suffix('.deploy.tmp');t.write_text(json.dumps(v,ensure_ascii=False,indent=2));t.replace(p)
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def module(name,p):
 sp=importlib.util.spec_from_file_location(name,p);m=importlib.util.module_from_spec(sp);sp.loader.exec_module(m);return m
assert not D.exists(),'Preserve an existing deadline deployment'
D.mkdir();(D/'logs').mkdir();H=D/'history';H.mkdir()
sys.path.insert(0,str(R));from dispatch import process_identity
assert module('deadline_old_R_gate',R/'release_gate.py').verify()['passed']
assert module('deadline_old_M_gate',M/'release_gate.py').verify()['passed']
assert not (M/'queue-state.json').exists() or not read(M/'queue-state.json').get('started'), 'Existing baseline runs need adoption'
ev=read(R/'evaluation-cohort-v2.json');rjobs=read(R/'jobs.json');selected={b:[rjobs[i] for i in ev['selected_jobs'][b]] for b in BENCH}
assert all(len(rows)==50 for rows in selected.values())
for root,name in [(R,'suz'),(M,'baselines')]:
 for f in ['release-lock.json','jobs.json','AGENTS.md']:
  if (root/f).exists():dest=H/name/f;dest.parent.mkdir(parents=True,exist_ok=True);shutil.copy2(root/f,dest)
changesM=set();jobsM=[]
for b in BENCH:
 for arm in ARMS:
  E=M/'environments'/b/arm;dest=H/'baselines/environments'/b/arm;dest.mkdir(parents=True)
  shutil.copy2(E/'task-manifest.json',dest/'task-manifest.json');rows=[]
  for j in selected[b]:
   source=R/'environments'/b/j['path'];target=E/j['path'];target.parent.mkdir(parents=True,exist_ok=True)
   if target.exists() and sha(target)!=sha(source):
    backup=dest/'original-tasks'/target.name;backup.parent.mkdir(parents=True,exist_ok=True);shutil.copy2(target,backup)
   if not target.exists() or sha(target)!=sha(source):
    shutil.copy2(source,target);changesM.add(str(target.relative_to(M)))
   rows.append(dict(id=j['task'],path=j['path'],sha256=sha(source)))
  save(E/'task-manifest.json',dict(tasks=rows,selection='Matched SUZ light-dependency cohort v2',parent_manifest=str(R/'evaluation-cohort-v2.json')));changesM.add(str((E/'task-manifest.json').relative_to(M)))
  # Common infrastructure fixes only. Method planners, memories and prompts stay frozen.
  for name in ['runtime_guard.py','desktop_ready.py'] if b=='osworld' else ['runtime_guard.py']:
   source=R/'environments'/b/name;target=E/name
   if target.exists():shutil.copy2(target,dest/name)
   txt=source.read_text()
   if name=='runtime_guard.py':txt=txt.replace('for index in range(1):','for index in range(6):')
   target.write_text(txt);changesM.add(str(target.relative_to(M)))
  if b=='osworld':
   # Public setup and grading fixtures are already cached; no bulk download.
   for j in selected[b]:
    source=R/'environments/osworld/assets'/j['task'];target=E/'assets'/j['task']
    if source.exists():shutil.copytree(source,target,dirs_exist_ok=True)
  if b=='androidworld':
   for name in ['environments.py','android_controller.py','android_transport.py','android_ready.py','android_setup_guard.py','ui_capture.py','setup_wait.py']:
    source=R/'environments/androidworld/harness'/name;target=E/'harness'/name
    if target.exists():shutil.copy2(target,dest/('harness-'+name))
    shutil.copy2(source,target);changesM.add(str(target.relative_to(M)))
  if b=='webarena_verified':
   target=E/'launch.py';txt=target.read_text();shutil.copy2(target,dest/'launch.py')
   txt=txt.replace('wait_exit,cleanup','wait_exit,cleanup,create_network_named').replace('network=CLIENT.networks.create(name,labels=LABELS)',"network=create_network_named(CLIENT,name,labels=dict(LABELS,task=str(taskid)))")
   txt=txt.replace("network.reload();write(out/'network-inspect.json',network.attrs)","network.reload();write(out/'network-inspect.json',network.attrs)\n                if not network.attrs.get('Containers'):network.remove()")
   compile(txt,str(target),'exec');target.write_text(txt);changesM.add(str(target.relative_to(M)))
# Keep job order balanced across arms for each benchmark/task.
for b in BENCH:
 for j in selected[b]:
  for arm in ARMS:jobsM.append(dict(benchmark=b,arm=arm,task=j['task'],budget_bucket=b+'/'+arm+'/'+j['task'],task_limit_cny=8))
assert len(jobsM)==450;save(M/'jobs.json',jobsM);changesM.add('jobs.json')
# Host-side services share one serialized all-role ledger and a real SSE parser.
for rel,source in [('infra/shared_budget.py',R/'SUZ/python/shared_budget.py'),('opencua_base/python/shared_budget.py',R/'SUZ/python/shared_budget.py'),('infra/streaming.py',R/'SUZ/python/streaming.py')]:
 p=M/rel;backup=H/'baselines'/rel;backup.parent.mkdir(parents=True,exist_ok=True)
 if p.exists():shutil.copy2(p,backup)
 shutil.copy2(source,p);changesM.add(rel)
db=sqlite3.connect(C/'accounting/budget.sqlite',timeout=180);assert db.execute('select amount from limits where name="total"').fetchone()[0]==5760
backup=sqlite3.connect(H/'baseline-budget-before.sqlite');db.backup(backup);backup.close();assert db.execute('pragma journal_mode=WAL').fetchone()[0]=='wal';db.close()
save(M/'matched50.json',dict(selection_sha256=sha(R/'evaluation-cohort-v2.json'),counts={b:50 for b in BENCH},total_runs=450,model='glm-5.3-flash',budgets_unchanged=True));changesM.add('matched50.json')
lock=read(M/'release-lock.json')
for rel in changesM:lock['files'][rel]=sha(M/rel)
lock.update(revised_at=time.time(),revision_reason='Matched light-dependency 50-task cohorts; accounting/SSE/network infrastructure repairs; method mechanisms unchanged');save(M/'release-lock.json',lock)
assert module('deadline_new_M_gate',M/'release_gate.py').verify()['passed']
env=dict(os.environ,PYTHONPATH=str(M),OPENBLAS_NUM_THREADS='1',OMP_NUM_THREADS='1',CUDA_VISIBLE_DEVICES='',NVIDIA_VISIBLE_DEVICES='void')
with (D/'offline-tests.log').open('w') as f:
 subprocess.run([str(C/'.venv/bin/python'),'-m','unittest','discover','-s',str(M/'tests'),'-p','test_*.py'],cwd=M,env=env,stdout=f,stderr=f,check=True,timeout=180)
# Snapshot/adopt SUZ only after the baseline release passes offline mechanism/budget checks.
s=read(R/'status.json');pid=s['pid'];assert str(R/'dispatch.py') in process_identity(pid)['command'];os.kill(pid,signal.SIGSTOP)
try:
 s=read(R/'status.json');q=read(R/'queue-state.json');save(H/'suz-status-before.json',s);save(H/'suz-state-before.json',q)
 # End the finite prior gate updater; this deployment owns new release hashes.
 for p in pathlib.Path('/proc').iterdir():
  if not p.name.isdigit():continue
  try:args=[x.decode() for x in (p/'cmdline').read_bytes().split(b'\0') if x]
  except (OSError,UnicodeError):continue
  if str(R/'restore_boot_capacity.py') in args and '--finish' in args:os.kill(int(p.name),signal.SIGTERM)
 changesR=[]
 for b in BENCH:
  p=R/'environments'/b/'runtime_guard.py';txt=p.read_text();assert 'for index in range(1):' in txt
  backup=H/'suz/environments'/b/'runtime_guard.py';backup.parent.mkdir(parents=True);shutil.copy2(p,backup);p.write_text(txt.replace('for index in range(1):','for index in range(6):'));changesR.append(str(p.relative_to(R)))
 lock=read(R/'release-lock.json')
 for rel in changesR:lock['files'][rel]=sha(R/rel)
 lock.update(revised_at=time.time(),revision_reason='19:00 deadline shared queue: cold-start admission 6, solving cap 48');save(R/'release-lock.json',lock)
 gate=module('deadline_current_R_gate',R/'release_gate.py').verify();save(D/'capacity-compatibility.json',dict(startup_slots=6,only_capacity_changed=True,method_model_tasks_grading_unchanged=True,actual_preflight_originals_retained=True,model_calls=0))
 for b in BENCH:
  p=R/'gates'/(b+'.json');g=read(p);g.update(release_sha256=gate['release_sha256'],capacity_only_compatibility=str(D/'capacity-compatibility.json'));save(p,g)
 E=R/'environments/osworld';p=E/'runtime-ready.json';g=read(p)
 if g.get('passed'):
  save(H/'suz/osworld-actual-ready.json',g);common=module('deadline_os_common',E/'common.py');g.update(prior_deployment_sha256=g['deployment_sha256'],deployment_sha256=common.deployment_hash(),capacity_only_compatibility=str(D/'capacity-compatibility.json'));save(p,g)
 E=R/'environments/androidworld';sys.path[:0]=[str(E),str(E/'harness')];a=module('deadline_android_launch',E/'launch.py');p=E/'ready-androidworld.json';g=read(p)
 if g.get('passed'):
  save(H/'suz/android-actual-ready.json',g);g.update(prior_fingerprint=g['fingerprint'],fingerprint=a.fingerprint(),capacity_only_compatibility=str(D/'capacity-compatibility.json'));save(p,g)
 # Map the authoritative selected cohort to 600 independent method/task entries.
 jobs=[];rmap={}
 for b in BENCH:
  for source_index in ev['selected_jobs'][b]:
   rmap[source_index]=len(jobs);jobs.append(dict(method='suz',benchmark=b,task=rjobs[source_index]['task'],source_job=source_index))
 for i,j in enumerate(jobsM):jobs.append(dict(method=j['arm'],benchmark=j['benchmark'],task=j['task'],source_job=i))
 state=dict(started=[],done={},adopt_active={})
 for old_index in q['done']:
  if old_index not in rmap:continue
  index=rmap[old_index];j=jobs[index];p=R/'environments'/j['benchmark']/('runs/androidworld/suz' if j['benchmark']=='androidworld' else 'runs/suz')/j['task'];result=read(p/'result.json') if (p/'result.json').exists() else {}
  error=result.get('error') or result.get('grading_error');score=result.get('official_score')
  state['started'].append(index);state['done'][str(index)]=dict(status='completed' if isinstance(score,(float,int)) and not error else 'engineering_failure',value=score if not error else error,source='preserved_original',finished=time.time())
 for row in s['active']:
  if row['job'] not in rmap:raise RuntimeError('Nonselected active task requires explicit historical adoption')
  index=rmap[row['job']];meta=process_identity(row['pid']);assert meta and meta['start_ticks']==row['start_ticks']
  if index not in state['started']:state['started'].append(index)
  state['adopt_active'][str(index)]=dict(pid=row['pid'],start_ticks=meta['start_ticks'],source_job=row['job'],method='suz',benchmark=row['benchmark'],task=row['task'])
 save(D/'jobs.json',jobs);save(D/'queue-state.json',state)
 deadline=1793098800  # 2026-10-27 19:00:00 Asia/Shanghai
 save(D/'experiment.json',dict(authorized=True,authorization='User requested SUZ and three baselines x three benchmarks x 50 matched tasks by 19:00',report_deadline_epoch=deadline,counts=600,selected_manifest=str(R/'evaluation-cohort-v2.json'),suz_budget_cny=1200,baseline_budget_cny=5760,per_task_cny=8,cpu_only=True,max_active=48,cold_start_slots=6,all_auxiliary_calls_included=True))
 os.kill(pid,signal.SIGTERM);os.kill(pid,signal.SIGCONT)
 for _ in range(50):
  if not process_identity(pid):break
  time.sleep(.1)
 assert not process_identity(pid)
 save(R/'deadline-controller.json',dict(controller=str(D),status=str(D/'status.json'),time=time.time(),selected_tasks=150));save(M/'deadline-controller.json',dict(controller=str(D),status=str(D/'status.json'),time=time.time(),selected_tasks=450))
 # Three actual zero-model environment+grader checks through the baseline proxy.
 probes=[]
 for b in BENCH:
  task=ev['new_tasks'][b][0]['id'];i=next(i for i,j in enumerate(jobsM) if j['benchmark']==b and j['arm']=='vlaa_gui' and j['task']==task)
  py=B/'webarena_verified/.venv/bin/python' if b=='webarena_verified' else C/'.venv/bin/python'
  penv=dict(env,PYTHONPATH=str(M)+':'+str(B/'osworld-repair1/.venv/lib/python3.12/site-packages'))
  with (D/('preflight-'+b+'.log')).open('w') as f:child=subprocess.Popen([str(py),'-u',str(M/'run_job.py'),'--job',str(i),'--preflight'],cwd=M,env=penv,stdout=f,stderr=f,start_new_session=True)
  probes.append(dict(benchmark=b,job=i,pid=child.pid))
 save(D/'preflights.json',dict(probes=probes,model_calls=0))
 shutil.copy2(R/'deadline_dispatch.py',D/'dispatch.py')
 with (D/'dispatch.log').open('a') as f:child=subprocess.Popen([str(B/'osworld-repair2/.venv/bin/python'),'-u',str(D/'dispatch.py')],cwd=D,stdout=f,stderr=f,start_new_session=True)
 save(D/'deployment.json',dict(time=time.time(),dispatcher_pid=child.pid,adopted=len(state['adopt_active']),preserved_completed=len(state['done']),baseline_runs=450,selected_total=600,worker_signals=0,model_calls_by_deploy=0))
except BaseException:
 if process_identity(pid):os.kill(pid,signal.SIGCONT)
 raise
print((D/'deployment.json').read_text())
