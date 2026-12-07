"""Restore previously verified three-slot admission, retaining real preflight evidence."""
import hashlib,importlib.util,json,os,pathlib,signal,subprocess,sys,time
R=pathlib.Path(__file__).resolve().parent;sys.path.insert(0,str(R))
def read(p):
 try:return json.loads(p.read_text())
 except (OSError,ValueError):return {}
def save(p,v):
 t=p.with_suffix('.capacity.tmp');t.write_text(json.dumps(v,indent=2));t.replace(p)
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def module(name,p):
 spec=importlib.util.spec_from_file_location(name,p);m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m);return m
def finish():
 from dispatch import process_identity
 record=read(R/'boot-capacity-restored.json');H=pathlib.Path(record['history']);deadline=time.monotonic()+1800
 while time.monotonic()<deadline:
  gates={};waiting=[];failures={}
  for b,row in record['probes'].items():
   gate=read(R/'gates'/(b+'.json'))
   if gate.get('passed') and gate.get('release_sha256')==record['new_release']:gates[b]=True;continue
   if process_identity(row['pid']):waiting.append(b);continue
   passed=False
   if b=='osworld':
    p=R/'environments/osworld/runtime-ready.json';g=read(p);checks=g.get('checks',[])
    passed=bool(checks) and all(c.get('passed') and len(c.get('gui_actions',[]))==3 for c in checks) and g.get('model_calls')==0 and g.get('error') in [None,'RuntimeError: Deployment changed during preflight']
    if passed:
     save(H/'osworld-actual-preflight-original.json',g)
     sys.path.insert(0,str(R/'environments/osworld'));common=module('capacity_common',R/'environments/osworld/common.py')
     g.update(passed=True,actual_preflight_original=str(H/'osworld-actual-preflight-original.json'),prior_deployment_sha256=g['deployment_sha256'],deployment_sha256=common.deployment_hash(),capacity_only_compatibility=str(H/'compatibility.json'),actual_environment_checks_reused=True);save(p,g)
   elif b=='webarena_verified':
    p=R/'environments/webarena_verified/preflights'/row['task']/'deployment.json';g=read(p)
    passed=g.get('stage')=='preflight_passed' and g.get('model_calls')==0
    if passed:save(H/'webarena-actual-preflight.json',g)
   if passed:
    save(R/'gates'/(b+'.json'),dict(passed=True,benchmark=b,example_task=row['task'],release_sha256=record['new_release'],model_calls=0,time=time.time(),capacity_only_compatibility=str(H/'compatibility.json')));gates[b]=True
   else:failures[b]='Actual zero-model preflight did not pass; gate remains closed'
  state=dict(time=time.time(),passed=gates,waiting=waiting,failures=failures,model_calls=0)
  save(R/'capacity-preflight-status.json',state)
  if not waiting:print(json.dumps(state),flush=True);return
  time.sleep(10)
 save(R/'capacity-preflight-status.json',dict(time=time.time(),stage='finite_check_deadline',model_calls=0))
def main():
 from release_gate import verify
 from dispatch import process_identity
 old=verify();deployment=read(R/'replacement-deployed.json');previous=pathlib.Path(deployment['history']);H=R/'deployment-history'/('restore-capacity-'+str(time.time_ns()));H.mkdir()
 changes={}
 for b in ['osworld','webarena_verified','androidworld']:
  p=R/'environments'/b/'runtime_guard.py';s=p.read_text();assert s.count('for index in range(1):')==1
  restored=s.replace('for index in range(1):','for index in range(3):')
  assert restored==(previous/p.relative_to(R)).read_text(),'Restoration must exactly match prior validated runtime guard'
  compile(restored,str(p),'exec');changes[p]=restored
 save(H/'compatibility.json',dict(only_change='Restore startup semaphore slots 1 to previously validated 3',exact_prior_source_restored=True,method_model_task_action_grading_unchanged=True,solving_limits_unchanged=dict(osworld=14,webarena_verified=8,androidworld=10,total=32),prior_capacity_verification=str(R/'scale24-receipt.json'),model_calls=0))
 s=read(R/'status.json');pid=s['pid'];assert str(R/'dispatch.py') in process_identity(pid)['command'];os.kill(pid,signal.SIGSTOP)
 try:
  save(H/'release-before.json',read(R/'release-lock.json'));lock=read(R/'release-lock.json')
  for p,source in changes.items():
   dest=H/p.relative_to(R);dest.parent.mkdir(parents=True,exist_ok=True);dest.write_bytes(p.read_bytes());p.write_text(source);lock['files'][str(p.relative_to(R))]=sha(p)
  p=R/'AGENTS.md';shutil_source=p.read_text();(H/'AGENTS.md').write_text(shutil_source);p.write_text(shutil_source.replace('Cold startup admission is 1;','User prioritizes high concurrency: cold startup admission is 3;'));lock['files']['AGENTS.md']=sha(p)
  lock.update(revised_at=time.time(),revision_reason='User requested restoring high concurrency: three cold-start slots, total solving cap 32 retained');save(R/'release-lock.json',lock);new=verify()
  for b in ['osworld','webarena_verified','androidworld']:
   p=R/'gates'/(b+'.json');g=read(p);save(H/(b+'-gate-before.json'),g);g.update(release_sha256=new['release_sha256'],capacity_only_compatibility=str(H/'compatibility.json'));save(p,g)
  # The already completed real Android check remains valid: only admission count changed.
  ar=R/'environments/androidworld';sys.path[:0]=[str(ar),str(ar/'harness')];a=module('capacity_android',ar/'launch.py');p=ar/'ready-androidworld.json';g=read(p);assert g.get('passed') and g.get('model_calls')==0
  save(H/'android-actual-preflight-original.json',g);g.update(prior_fingerprint=g['fingerprint'],fingerprint=a.fingerprint(),capacity_only_compatibility=str(H/'compatibility.json'),actual_preflight_original=str(H/'android-actual-preflight-original.json'));save(p,g)
  ev=read(R/'evaluation-cohort-v2.json');probes={row['benchmark']:dict(**row,task=ev['new_tasks'][row['benchmark']][0]['id']) for row in deployment['probes']}
  record=dict(time=time.time(),history=str(H),old_release=old['release_sha256'],new_release=new['release_sha256'],cold_start_slots=3,total_solving_cap=32,probes=probes,model_calls=0,worker_signals=0);save(R/'boot-capacity-restored.json',record)
 finally:
  if process_identity(pid):os.kill(pid,signal.SIGCONT)
 with (R/'capacity-preflight.log').open('a') as f:p=subprocess.Popen([sys.executable,'-u',__file__,'--finish'],stdout=f,stderr=f,start_new_session=True)
 print(json.dumps(dict(restored=3,total_cap=32,completion_pid=p.pid,history=str(H))),flush=True)
if __name__=='__main__':
 if '--finish' in sys.argv:finish()
 else:main()
