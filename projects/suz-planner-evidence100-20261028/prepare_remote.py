"""Prepare a separate authorized 100-task CPU experiment; never start paid calls here."""
from pathlib import Path
import hashlib,json,os,shutil,sys,time
P=Path('/data/share/lizh639');N=P/'suz-planner-evidence100-20261028'
OLD=P/'suz-v05-matched100-20261028';BASE=P/'suz-v05-r21-20261028';C=P/'SUZ-planner-evidence-20261028'
def read(p):return json.loads(p.read_text())
def save(p,x):p.parent.mkdir(parents=True,exist_ok=True);p.write_text(json.dumps(x,indent=2,ensure_ascii=False))
def digest(p):return hashlib.sha256(p.read_bytes()).hexdigest()
assert not N.exists(),'Refuse to overwrite existing campaign'
test=(C/'validation3.log').read_text()
assert 'pass 72' in test and 'fail 0' in test and 'Ran 130 tests' in test and '\nOK\n' in test and 'FAILED (' not in test,'Regression gate failed'
N.mkdir()
shutil.copytree(C,N/'SUZ',ignore=shutil.ignore_patterns('__pycache__','*.log'))
for folder in ['control','logs','gates','accounting','history','preflight-logs']: (N/folder).mkdir()
for f in ['jobs.json','evaluation-cohort-v2.json','webarena-verified-full.json','record_archive.py','run_job.py','release_gate.py','preflight_web_grader.py','runtime_preflight.py']:
 shutil.copy2(BASE/f if (BASE/f).exists() else OLD/f,N/f)
jobs=read(N/'jobs.json');assert len(jobs)==100
assert sum(j['benchmark']=='osworld' for j in jobs)==50
for b in ['osworld','webarena_verified']:
 src=BASE/'environments'/b;dst=N/'environments'/b
 dst.mkdir(parents=True)
 for q in src.iterdir():
  if q.name in ['runs','preflights','preflight','SUZ','__pycache__','runtime-ready.json']:continue
  if q.is_symlink():(dst/q.name).symlink_to(q.resolve())
  elif q.is_dir():shutil.copytree(q,dst/q.name,ignore=shutil.ignore_patterns('__pycache__'))
  else:shutil.copy2(q,dst/q.name)
 (dst/'SUZ').symlink_to(N/'SUZ')
 cfg=read(dst/'model-config.json')
 assert cfg.get('solver_model') and cfg.get('allow_live') is True
 assert not any(k.lower() in ['api_key','password','token'] for k in cfg),'No inline credentials'
 cfg.update(hld_critic=True,planner_contract=True,adaptive_recovery=True,active_verification=True,
   route_feedback=True,semantic_completion_audit=True,budget_cny=8)
 cfg.pop('visual_warnings',None);cfg.pop('visual_overlay',None)
 cfg['gui_sync']=read(C/'config/example.json')['gui_sync']
 cfg['gui_sync']['ocr'].update(read(C/('config/ocr-host.json' if b=='osworld' else 'config/ocr-web.json')))
 # The OCR files hold only an OCR object; normalize explicit nesting below.
 if 'gui_sync' in cfg['gui_sync']['ocr']:
  cfg['gui_sync']['ocr']=cfg['gui_sync']['ocr']['gui_sync']['ocr']
 elif 'ocr' in cfg['gui_sync']['ocr']:
  cfg['gui_sync']['ocr']=cfg['gui_sync']['ocr']['ocr']
 save(dst/'model-config.json',cfg)
 guard=dst/'runtime_guard.py';s=guard.read_text().replace('range(6):\n            name=','range(2):\n            name=')
 guard.write_text(s)
 if b=='webarena_verified':
  launch=dst/'launch.py';s=launch.read_text().replace("IMAGE='suz-web-runtime-fixed:20261026'","IMAGE='suz-web-ocr-cpu:20261028'")
  s=s.replace("'experiment':'suz-two-bench-unbounded-20261027'","'experiment':'suz-planner-evidence100-20261028'")
  launch.write_text(s)
  # Keep benchmark login setup already on this server; transfer no account strings.
  worker=dst/'harness/web_worker.py';s=worker.read_text()
  s=s.replace("agent=SUZAgent(cfg,out,node='/usr/local/bin/node');agent.system_prompt+=ANSWER_POLICY", "agent=SUZAgent(cfg,out,node='/usr/local/bin/node');agent.system_prompt+=ANSWER_POLICY\n        from python.gui_sync import ObservationGate\n        observation_gate=ObservationGate(cfg,out)\n        obs=observation_gate.observe(env,obs,phase='initial')")
  s=s.replace("{'screenshot':obs['screenshot']},step_idx=i)","{'screenshot':obs['screenshot'],'observation_sync':obs.get('observation_sync'),'transient_keyframes':obs.get('transient_keyframes',[])},step_idx=i)")
  s=s.replace("for action in actions:obs,_,_,_=env.step(action,pause=2)","batch_frames=[]\n                    for action in actions:\n                        obs,_,_,_=observation_gate.step(env,action,obs)\n                        batch_frames.extend(obs.get('transient_keyframes',[]))\n                    obs['transient_keyframes']=batch_frames")
  s=s.replace("obs={'screenshot':env.get_screenshot()}\n                steps", "if not observation_gate.enabled:obs={'screenshot':env.get_screenshot()}\n                steps")
  assert 'observation_gate.step' in s and "'transient_keyframes'" in s
  worker.write_text(s)
 for q in dst.rglob('*.py'):compile(q.read_text(),str(q),'exec')
save(N/'experiment.json',dict(authorized=True,created=time.time(),method='SUZ Planner checklist + historical keyframes + isolated HLD Critic',
 total_budget_cny=800,per_task_cny=8,tasks=100,model='same as historical frozen config',cpu_only=True,
 baseline_reruns=0,historical_source=str(OLD),historical_budget16_tasks=[10,12,54,69],
 note='Historical comparison; changes include prior HLD Critic, removed red crosses, synchronization, OCR and this upgrade. No causal attribution to a single feature.'))
for name in ['jobs.json','queue-state.json','status.json','source-lock.json','release-lock.json']:
 shutil.copy2(OLD/name,N/'history'/('old-'+name))
source={q.relative_to(N/'SUZ').as_posix():digest(q) for q in (N/'SUZ').rglob('*') if q.is_file() and '__pycache__' not in q.parts and q.suffix in ['.py','.mjs','.json']}
save(N/'source-lock.json',dict(files=source,version='planner-evidence-v1',created=time.time()))
proof=dict(passed=True,model_calls=0,node_tests=72,python_tests=130,source_lock_sha256=digest(N/'source-lock.json'),test_log_sha256=digest(C/'validation3.log'))
save(N/'runtime-regression.json',proof)
for b in ['osworld','webarena_verified']:
 dst=N/'environments'/b
 if b=='webarena_verified':
  shutil.copy2(N/'source-lock.json',dst/'source-lock.json')
  shutil.copy2(N/'runtime-regression.json',dst/'harness/runtime-regression.json')
save(N/'control/concurrency.json',dict(max_active=24,osworld=12,webarena_verified=12,global_with_prior_round=48))
# Initialize a new campaign ledger without importing or refunding any historical charges.
sys.path.insert(0,str(N/'SUZ'))
from python.shared_budget import SharedBudget
for j in jobs:
 b=SharedBudget(dict(path=str(N/'accounting/budget.sqlite'),bucket=j['benchmark']+'/suz/'+j['task'],total_limit_cny=800,bucket_limit_cny=8))
 if b._db:b._db.close()
# Independent queue, with repair admission disabled until a failure has been diagnosed.
s=(OLD/'dispatch_repair_r21.py').read_text()
s=s.replace('from r18_admission import apply as apply_r18','')
start=s.index('    entry=read(N/');end=s.index('\ndef directory(job)',start)
s=s[:start]+'    return N\n'+s[end:]
s=s.replace('        apply_r18(N,jobs,state,new_suz=True)','')
start=s.index('        assert task_cap==(');end=s.index('\n    return task_cap',start)
s=s[:start]+'        assert task_cap==8'+s[end:]
start=s.index("per_task_overrides_cny={");end=s.index(')',start)
s=s[:start]+'per_task_overrides_cny={}'+s[end:]
(N/'dispatch.py').write_text(s)
compile(s,str(N/'dispatch.py'),'exec')
# Record a frozen release fingerprint, environment gates will be earned by actual preflights.
files={q.relative_to(N).as_posix():digest(q) for q in N.rglob('*') if q.is_file() and not q.is_symlink()
 and not any(x in q.relative_to(N).parts for x in ['history','accounting','logs','gates','preflight-logs','control','__pycache__'])
 and q.suffix in ['.py','.mjs','.json'] and q.name not in ['release-lock.json','runtime-ready.json','runtime-regression.json','grader-ready.json']}
save(N/'release-lock.json',dict(files=files,created=time.time()))
save(N/'prepared.json',dict(prepared=True,started=False,paid_calls=0,budget_cny=800,per_task_cny=8,cpu_only=True,root=str(N)))
print(json.dumps(read(N/'prepared.json')))
