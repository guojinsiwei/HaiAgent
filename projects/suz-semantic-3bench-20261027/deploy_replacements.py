"""Append screened tasks; preserve original indices/results and the same global budget."""
import hashlib,json,os,pathlib,shutil,signal,sqlite3,subprocess,sys,time
R=pathlib.Path(__file__).resolve().parent;sys.path.insert(0,str(R))
from release_gate import verify
from dispatch import process_identity,recover_active
def read(p):return json.loads(p.read_text())
def save(p,v):
 t=p.with_suffix('.replacement.tmp');t.write_text(json.dumps(v,indent=2));t.replace(p)
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
S=R/'replacement-stage';ev=read(S/'evaluation-cohort-v2.json');oldjobs=read(R/'jobs.json');jobs=read(S/'jobs.json');assert jobs[:150]==oldjobs and len(jobs)==191
assert not (R/'evaluation-cohort-v2.json').exists(),'Do not deploy twice'
original=verify();H=R/'deployment-history'/('replacement-'+str(time.time_ns()));H.mkdir()
db=sqlite3.connect('file:'+str(R/'accounting/budget.sqlite')+'?mode=ro',uri=True,timeout=30)
total=db.execute('select coalesce(sum(charge),0) from calls').fetchone()[0];assert db.execute('select amount from limits where name="total"').fetchone()[0]==1200
assert 1200-total>=41*8+12*8,'Insufficient remaining cumulative budget';db.close()
changes={}
dispatch=(R/'dispatch.py').read_text();assert 'assert len(jobs)==150' in dispatch
dispatch=dispatch.replace('assert len(jobs)==150',"assert len(jobs)==read(R/'experiment.json')['historical_job_count']")
dispatch=dispatch.replace("    return str(index) in read(R/'task-holds.json').get('jobs',{})", "    selected=read(R/'evaluation-cohort-v2.json').get('selected_jobs',{})\n    return str(index) in read(R/'task-holds.json').get('jobs',{}) or index not in {i for rows in selected.values() for i in rows}")
dispatch=dispatch.replace("stage=stage,planned=150,started=", "stage=stage,planned=150,historical_planned=len(jobs),evaluation_revision=2,selected_finished=sum(i in {x for rows in read(R/'evaluation-cohort-v2.json')['selected_jobs'].values() for x in rows} for i in state['done']),started=")
dispatch=dispatch.replace("len(state['done'])==150", "len(state['done'])==len(jobs)")
changes[R/'dispatch.py']=dispatch
runjob=(R/'run_job.py').read_text();needle="    if not a.preflight and str(a.job) in read(R/'task-holds.json').get('jobs',{}):"
assert needle in runjob
runjob=runjob.replace(needle,"    if not a.preflight and a.job not in {i for rows in read(R/'evaluation-cohort-v2.json')['selected_jobs'].values() for i in rows}:raise RuntimeError('Task excluded from light-dependency cohort v2')\n"+needle)
changes[R/'run_job.py']=runjob
gate=(R/'release_gate.py').read_text();needle="    return dict(passed=True,release_sha256=sha(R/'release-lock.json'),model_calls=0)";assert needle in gate
gate=gate.replace(needle,"""    if e.get('evaluation_revision')==2:
        evaluation=json.loads((R/'evaluation-cohort-v2.json').read_text());jobs=json.loads((R/'jobs.json').read_text())
        assert len(jobs)==e['historical_job_count']==evaluation['historical_job_count']
        assert sum(len(rows) for rows in evaluation['selected_jobs'].values())==150
        for benchmark,indices in evaluation['selected_jobs'].items():
            assert len(indices)==len(set(indices))==50
            assert all(jobs[i]['benchmark']==benchmark for i in indices)
            assert len({jobs[i]['task'] for i in indices})==50
    return dict(passed=True,release_sha256=sha(R/'release-lock.json'),model_calls=0)""")
changes[R/'release_gate.py']=gate
status=(R/'status.py').read_text();status=status.replace("            if j['benchmark']!=b:continue", "            if j['benchmark']!=b or j['task'] not in {jobs[i]['task'] for i in read(R/'evaluation-cohort-v2.json')['selected_jobs'][b]}:continue")
changes[R/'status.py']=status
for b in ['osworld','webarena_verified','androidworld']:
 p=R/'environments'/b/'runtime_guard.py';s=p.read_text();assert s.count('for index in range(3):')==1
 changes[p]=s.replace('for index in range(3):','for index in range(1):')
for p,s in changes.items():compile(s,str(p),'exec')
save(H/'validation.json',dict(passed=True,original_jobs_unchanged=True,new_task_count=41,selected_per_benchmark=50,original_budget_limit=1200,accounted_including_reservations=total,remaining=1200-total,required_new_maximum=328,source_method_unchanged=True,model_calls=0))
s=read(R/'status.json');pid=s['pid'];assert str(R/'dispatch.py') in process_identity(pid)['command'];os.kill(pid,signal.SIGSTOP)
try:
 s=read(R/'status.json');q=read(R/'queue-state.json');recover_active(q,oldjobs,original);save(H/'status-before.json',s);save(H/'state-before.json',q);save(H/'release-before.json',read(R/'release-lock.json'))
 lock=read(R/'release-lock.json')
 for name in ['experiment.json','jobs.json','AGENTS.md']:
  shutil.copy2(R/name,H/name)
 experiment=read(R/'experiment.json');experiment.update(evaluation_revision=2,historical_job_count=191,replacement_authorization='User requested replacement tasks from remaining benchmark pools, maintaining 50 per benchmark and existing budget',replacement_manifest='evaluation-cohort-v2.json');save(R/'experiment.json',experiment)
 save(R/'jobs.json',jobs);save(R/'evaluation-cohort-v2.json',ev)
 changed={'experiment.json','jobs.json','evaluation-cohort-v2.json'}
 for b in ['osworld','webarena_verified','androidworld']:
  E=R/'environments'/b;old=E/'task-manifest.json';dest=H/'environments'/b;dest.mkdir(parents=True,exist_ok=True);shutil.copy2(old,dest/'task-manifest.json')
  shutil.copy2(S/'environments'/b/'task-manifest.json',old);changed.add(str(old.relative_to(R)))
  for row in ev['new_tasks'][b]:
   target=E/row['path'];assert not target.exists();shutil.copy2(S/'environments'/b/row['path'],target);assert sha(target)==row['sha256'];changed.add(str(target.relative_to(R)))
  if b=='osworld':
   for row in ev['new_tasks'][b]:
    src=S/'environments/osworld/assets'/row['id'];target=E/'assets'/row['id'];assert not target.exists();shutil.copytree(src,target)
 for p,source in changes.items():
  dest=H/p.relative_to(R);dest.parent.mkdir(parents=True,exist_ok=True);shutil.copy2(p,dest);p.write_text(source);changed.add(str(p.relative_to(R)))
 (R/'AGENTS.md').write_text((R/'AGENTS.md').read_text()+"\n- User authorized resource-screened replacements on 2026-10-27. Original 150 indices/cohorts remain historical; evaluation-cohort-v2.json freezes 50 selected tasks per benchmark across 191 historical jobs. Global CNY 1200 and cumulative CNY 8 per task stay unchanged. No result-conditioned selection. Cold startup admission is 1; solving caps remain 14/8/10.\n")
 changed.add('AGENTS.md')
 for name in changed:lock['files'][name]=sha(R/name)
 lock.update(revised_at=time.time(),revision_reason='Resource-screened 50-task cohorts v2, append-only replacements, CPU startup admission 1, same method/model/budget')
 save(R/'release-lock.json',lock);release=sha(R/'release-lock.json')
 for b in ['osworld','webarena_verified','androidworld']:
  p=R/'gates'/(b+'.json');g=read(p);save(H/(b+'-gate-before.json'),g);g.update(passed=False,prior_release_sha256=g['release_sha256'],release_sha256=release,reason='Awaiting actual zero-model check for expanded task manifest');save(p,g)
 q['preflight_started']=list(set(q['preflight_started'])|{'osworld','webarena_verified','androidworld'});q['preflight_failed']=[];save(R/'queue-state.json',q)
 save(R/'adoption.json',dict(active=s['active']));os.kill(pid,signal.SIGTERM);os.kill(pid,signal.SIGCONT)
 for _ in range(50):
  if not process_identity(pid):break
  time.sleep(.1)
 assert not process_identity(pid)
 py=R.parent/'opencua-baseline-516-20261026/osworld-repair2/.venv/bin/python'
 with (R/'queue.log').open('a') as f:child=subprocess.Popen([str(py),'-u',str(R/'dispatch.py')],cwd=R,stdout=f,stderr=f,start_new_session=True)
 probes=[]
 for b,rows in ev['new_tasks'].items():
  # Real new representative task: three sequential actions and official grading.
  i=rows[0]['job']
  with (R/('replacement-preflight-'+b+'.log')).open('w') as f:p=subprocess.Popen([str(py),'-u',str(R/'run_job.py'),'--job',str(i),'--preflight'],cwd=R,stdout=f,stderr=f,start_new_session=True)
  probes.append(dict(benchmark=b,job=i,pid=p.pid))
 save(R/'replacement-deployed.json',dict(time=time.time(),history=str(H),scheduler_pid=child.pid,adopted=len(s['active']),probes=probes,added={b:len(v) for b,v in ev['new_tasks'].items()},selected_per_benchmark=50,budget_unchanged=True,worker_signals=0,model_calls_by_deploy=0))
except BaseException:
 if process_identity(pid):os.kill(pid,signal.SIGCONT)
 raise
print((R/'replacement-deployed.json').read_text())
