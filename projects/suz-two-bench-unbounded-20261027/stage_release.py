"""Prepare isolated SUZ v0.4 and paused baseline repairs; never starts paid work."""
import hashlib,json,pathlib,re,shutil,subprocess,time
P=pathlib.Path('/data/share/lizh639');R=P/'suz-semantic-3bench-20261027';M=P/'gui-methods-3x80-20261026/opencua-r1'
N=P/'suz-v04-android30-20261027';Q=P/'suz-two-bench-unbounded-20261027';ST=P/'two-bench-staging-20261027'
MAX=2**53-1
assert not (Q/'launched.json').exists(),'Do not mutate an active release'
ps=subprocess.run(['ps','-eo','args'],capture_output=True,text=True,check=True).stdout
assert not any(str(M/'method_service.py') in l or str(M/'run_job.py') in l for l in ps.splitlines()),'Baseline processes still active'
Q.mkdir(exist_ok=True);(Q/'control').mkdir(exist_ok=True);(Q/'validation').mkdir(exist_ok=True)
BACK=Q/'baseline-source-before-repair';BACK.mkdir(exist_ok=True)
def read(p):return json.loads(p.read_text())
def save(p,x):p.parent.mkdir(parents=True,exist_ok=True);p.write_text(json.dumps(x,ensure_ascii=False,indent=2))
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def link(dst,src):
 if not dst.exists() and not dst.is_symlink():dst.symlink_to(src,target_is_directory=src.is_dir())
def backup(p):
 dest=BACK/p.relative_to(M);dest.parent.mkdir(parents=True,exist_ok=True)
 if not dest.exists():shutil.copy2(p,dest)
def put(p,s):
 if p.suffix=='.py':compile(s,str(p),'exec')
 p.write_text(s)
def patch_runtime(p,baseline=False):
 if baseline:backup(p)
 s=p.read_text()
 # A paused worker stays alive with its GUI and memory. No request is sent while held.
 s=re.sub(r"        if cfg.get\('provider_hold_file'\) and Path\(cfg\['provider_hold_file'\]\).exists\(\):\n            raise RunStop\([^\n]*\)\n",'',s)
 s=s.replace('        cfg = self.config\n        with self.lock:', '        cfg = self.config\n        from .provider_pause import wait_while_held\n        wait_while_held(cfg)\n        with self.lock:')
 s=s.replace('        key = os.environ.get(self.config.get("api_key_env", "SUZ_API_KEY"), "")','        from .provider_pause import current_key\n        key = current_key(self.config)')
 s=re.sub(r"            if exc.code in \{401,402,403\} and self.config.get\('provider_hold_file'\):\n                Path\(self.config\['provider_hold_file'\]\).write_text\([^\n]*\)\n",'',s)
 marker="            error=TransientTransport if exc.code"
 if 'recovered_1210=' not in s:
  s=s.replace(marker,"            try: detail=json.loads(body).get('error',{})\n            except (ValueError,TypeError,AttributeError):detail={}\n            recovered_1210=(exc.code==400 and str(detail.get('code'))=='1210' and detail.get('type')=='upstream_error' and self.config.get('recover_upstream_1210',False))\n"+marker)
  s=s.replace('if exc.code in {408,429,500,502,503,504} else RunStop','if exc.code in {408,429,500,502,503,504} or recovered_1210 else RunStop')
 s=s.replace(marker,"            if exc.code in {401,402,403} and self.config.get('provider_hold_file'):\n                from .provider_pause import hold_and_wait\n                hold_and_wait(self.config,exc.code)\n                raise TransientTransport('provider account changed; retry same pending request within cumulative budget') from None\n"+marker)
 s=s.replace("if not payload['max_tokens']<recovery<=self.config['max_output_tokens']:","if not (payload['max_tokens']<recovery<=self.config['max_output_tokens'] or self.config.get('bounded_response_recovery',False) and recovery==payload['max_tokens']==self.config['max_output_tokens']):")
 put(p,s);shutil.copy2(ST/'provider_pause.py',p.parent/'provider_pause.py')
def patch_vendor(p,baseline=False):
 if baseline:backup(p)
 s=p.read_text()
 if '        current_step = len(self.actions)\n' in s:
  start=s.index('        current_step = len(self.actions)\n');end=s.index('        return response, pyautogui_actions, other_cot',start)
  s=s[:start]+"        # Budget/outer loop owns stopping. Never replace a valid final action or DONE.\n\n"+s[end:];put(p,s)
 pin=p.parents[2]/'upstream-lock.json'
 if pin.exists():
  if baseline:backup(pin)
  lock=read(pin)
  for row in lock.get('files',[]):
   if row['path']=='opencua_agent.py':
    row.setdefault('upstream_original_sha256',row['sha256']);row['sha256']=sha(p)
  lock['local_execution_patch']='Remove forced FAIL at last allowed action; preserve original parsing, prompts and actions.';save(pin,lock)
def configured(base,key_path):
 c=dict(base);c.update(max_steps=MAX,max_requests=MAX,max_seconds=MAX,
  disable_step_limit=True,execution_limits={'steps':None,'all_role_requests':None,'task_wall_seconds':None,'stopping_budget_cny':8},
  max_verification_rounds=MAX,max_rejected_done=MAX,budget_cny=8,initial_output_tokens=16384,
  truncation_recovery_tokens=32768,max_output_tokens=32768,bounded_response_recovery=True,recover_upstream_1210=True,
  clock_start_at_first_request=True,provider_hold_file=str(Q/'control/provider-hold.json'),provider_key_file=str(key_path))
 return c

# Independent code copy: never change the Android v0.4 processes already running.
if not (Q/'SUZ').exists():shutil.copytree(N/'SUZ',Q/'SUZ',ignore=shutil.ignore_patterns('__pycache__','*.pyc'))
patch_runtime(Q/'SUZ/python/runtime.py');patch_vendor(Q/'SUZ/vendor/opencua/opencua_agent.py')
for name in ['jobs.json','evaluation-cohort-v2.json','selection-lock.json','webarena-verified-full.json','record_archive.py','preflight_web_grader.py']:
 if (R/name).exists():shutil.copy2(R/name,Q/name)
link(Q/'accounting',R/'accounting');link(Q/'cohorts',R/'cohorts');(Q/'gates').mkdir(exist_ok=True)
for b in ['osworld','webarena_verified']:
 old=R/'environments'/b;new=Q/'environments'/b;new.mkdir(parents=True,exist_ok=True)
 for p in old.iterdir():
  if p.name in ['runs','logs','preflights','runtime-ready.json','__pycache__','model-config.json','source-lock.json','SUZ']:continue
  if p.name=='tasks':
   if not (new/p.name).exists():shutil.copytree(p,new/p.name)
  elif p.name=='harness':
   if not (new/p.name).exists():shutil.copytree(p,new/p.name,ignore=shutil.ignore_patterns('__pycache__','*.pyc'))
  elif p.is_file():shutil.copy2(p,new/p.name)
  elif p.is_dir():link(new/p.name,p.resolve())
 link(new/'SUZ',Q/'SUZ')
 for f in [*new.glob('*.py'),*(new/'harness').glob('*.py')]:
  s=f.read_text().replace(str(R),str(Q)).replace("'experiment':'suz-semantic-3bench-20261027'","'experiment':'suz-two-bench-unbounded-20261027'")
  put(f,s)
 key=(old/'secrets/api-key').resolve() if b=='osworld' else P/'suz-osworld30-20261024/secrets/api-key'
 c=configured(read(old/'model-config.json'),key);c.update(active_verification=True,route_feedback=True,semantic_completion_audit=True)
 save(new/'model-config.json',c)
 if b=='webarena_verified':
  f=new/'harness/web_worker.py';s=f.read_text().replace("        from python.suz_agent import SUZAgent","        cfg.update(provider_hold_file='/control/provider-hold.json',provider_key_file='/secret/api-key')\n        from python.suz_agent import SUZAgent");put(f,s)
  f=new/'launch.py';s=f.read_text().replace("str(CAMPAIGN/'accounting'):{'bind':'/accounting','mode':'rw'}","str(CAMPAIGN/'accounting'):{'bind':'/accounting','mode':'rw'},str(CAMPAIGN/'control'):{'bind':'/control','mode':'rw'}");put(f,s)
  shutil.copy2(N/'runtime_preflight.py',new/'harness/runtime_preflight.py')
shutil.copy2(N/'runtime_preflight.py',Q/'runtime_preflight.py')
source_files={p.relative_to(Q/'SUZ').as_posix():sha(p) for p in (Q/'SUZ').rglob('*') if p.is_file() and '__pycache__' not in p.parts and p.suffix!='.pyc'}
save(Q/'source-lock.json',dict(files=source_files))
save(Q/'environments/webarena_verified/source-lock.json',dict(files=source_files))
save(Q/'experiment.json',dict(authorized=True,benchmarks=['osworld','webarena_verified'],tasks_per_benchmark=50,
 per_task_cumulative_cny=8,total_budget_cny=1200,shared_original_ledger=str(R/'accounting/budget.sqlite'),
 no_new_budget=True,method_version='SUZ v0.4 budget-only execution',concurrency=8,cpu_only=True,gpt_scheduler=False,
 selection='same frozen matched50; no old traces or outcomes exposed to agent'))

# No baseline workers are live. Preserve every changed source file before repairs.
for p in [M/'infra/runtime.py',M/'opencua_base/python/runtime.py']:patch_runtime(p,True)
patch_vendor(M/'opencua_base/vendor/opencua/opencua_agent.py',True)
for b in ['osworld','webarena_verified','androidworld']:
 for arm in ['vlaa_gui','asm','agent_s1_fixed']:
  f=M/'environments'/b/arm/'model-config.json';backup(f);save(f,configured(read(f),M.parent/'secrets/api-key'))
  if b=='androidworld':
   f=f.parent/'harness/worker.py';backup(f);s=f.read_text().replace("if args.benchmark=='androidworld':cfg['max_steps']=spec['max_steps']","if args.benchmark=='androidworld' and not cfg.get('disable_step_limit'):cfg['max_steps']=spec['max_steps']");put(f,s)
f=M/'method_service.py';backup(f);s=f.read_text().replace('deadline=time.monotonic()+12000',f'deadline=time.monotonic()+{MAX}').replace("assert 0<cfg['max_steps']<=1000",f"assert 0<cfg['max_steps']<={MAX}");put(f,s)
f=M/'run_job.py';backup(f);put(f,f.read_text().replace(',timeout=21600', ''))
lock=read(M/'release-lock.json')
for name in list(lock['files']):lock['files'][name]=sha(M/name)
for name in ['infra/provider_pause.py','opencua_base/python/provider_pause.py']:lock['files'][name]=sha(M/name)
lock.update(revised_at=time.time(),revision_reason='User requested removal of step/request/task wall hard caps; provider pause and credential reload; last-action boundary repaired')
save(M/'release-lock.json',lock)
save(Q/'staged.json',dict(time=time.time(),model_calls=0,baseline_processes_verified_absent=True,cpu_only=True,
 original_results_preserved=True,original_budgets_unchanged=True,changed_baseline_backups=str(BACK),max_compatibility_integer=MAX,
 explanation='Legacy APIs require finite integers; sentinel is adapter compatibility only. Practical stopping uses original money caps.'))
print(json.dumps(dict(root=str(Q),source_files=len(source_files),model_calls=0,stage='prepared')))
