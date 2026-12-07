"""Build an independent 30-way CPU campaign; existing queues remain paused."""
import hashlib,importlib.util,json,os,pathlib,shutil,sqlite3,subprocess,time,zipfile
P=pathlib.Path('/data/share/lizh639');OLD=P/'suz-semantic-3bench-20261027'
N=P/'suz-v04-android30-20261027';H=N/'environments/androidworld'
def read(p):return json.loads(p.read_text())
def save(p,x):p.parent.mkdir(parents=True,exist_ok=True);p.write_text(json.dumps(x,ensure_ascii=False,indent=2))
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
assert not (N/'launch-receipt.json').exists(),'Already launched; do not replay'
N.mkdir(exist_ok=True)
with zipfile.ZipFile(P/'v04-deployment-20261027.zip') as z:
 for item in z.namelist():
  path=(N/item).resolve();assert path.is_relative_to(N.resolve());path.parent.mkdir(parents=True,exist_ok=True);path.write_bytes(z.read(item))
# Preserve the server's validated fair FIFO WAL accounting implementation.
shutil.copy2(OLD/'SUZ/python/shared_budget.py',N/'SUZ/python/shared_budget.py')
cfg=read(OLD/'model-config.json');assert not any(k in cfg for k in ['api_key','password','token','secret'])
cfg.update(active_verification=True,route_feedback=True,semantic_completion_audit=True,max_verification_rounds=3,
 provider_hold_file='/accounting/provider-stop.json',allow_live=True,budget_cny=8)
cfg.pop('shared_budget',None)
save(N/'model-config.json',cfg)
runtime=N/'SUZ/python/runtime.py';source=runtime.read_text()
source=source.replace("        cfg = self.config\n        with self.lock:","        cfg = self.config\n        if cfg.get('provider_hold_file') and Path(cfg['provider_hold_file']).exists():\n            raise RunStop('Provider credit/authentication hold; no further request sent')\n        with self.lock:")
source=source.replace("            error=TransientTransport if exc.code", "            if exc.code in {401,402,403} and self.config.get('provider_hold_file'):\n                Path(self.config['provider_hold_file']).write_text(json.dumps({'http_status':exc.code,'time':time.time(),'reason':'provider rejected credit or authentication'}))\n            error=TransientTransport if exc.code")
source=source.replace("if not payload['max_tokens']<recovery<=self.config['max_output_tokens']:","if not (payload['max_tokens']<recovery<=self.config['max_output_tokens'] or self.config.get('bounded_response_recovery',False) and recovery==payload['max_tokens']==self.config['max_output_tokens']):")
compile(source,str(runtime),'exec');runtime.write_text(source)
origin=OLD/'environments/androidworld';H.mkdir(parents=True,exist_ok=True)
shutil.copytree(origin/'harness',H/'harness',dirs_exist_ok=True,ignore=shutil.ignore_patterns('__pycache__'))
for name in ['runtime_guard.py','launch.py']:shutil.copy2(origin/name,H/name)
for name in ['runtime_preflight.py','clipper_guard.py','deadline_guard.py']:shutil.copy2(N/name,H/'harness'/name)
(H/'SUZ').mkdir(exist_ok=True)
chosen=read(P/'gui-deadline600-20261027/drain-20261027/prepared/SUZ-v04-30-proposed.json')['tasks'];assert len(chosen)==30
for row in chosen:
 source=pathlib.Path(row['source']);assert sha(source)==row['sha256'];dest=H/row['path'];dest.parent.mkdir(parents=True,exist_ok=True);shutil.copy2(source,dest)
save(H/'task-manifest.json',dict(tasks=chosen,selection='Frozen SHA256 sample of previously run tasks; no scores used'))
save(H/'model-config.json',cfg)
worker=H/'harness/worker.py';code=worker.read_text().replace("'total_limit_cny':1200","'total_limit_cny':240")
code=code.replace("score=env.evaluate();assert", "from deadline_guard import evaluate\n            score=evaluate(env,300);assert")
code=code.replace("        try:result['official_score']=env.evaluate()", "        result.update(phase='grading',model_requests=len(agent.client.calls),accounted_cny=agent.client.spent,wall_seconds=time.time()-result['started'])\n        checkpoint=directory/'result.checkpoint.tmp';checkpoint.write_text(json.dumps(result,indent=2));checkpoint.replace(directory/'result.json')\n        from deadline_guard import evaluate\n        try:result['official_score']=evaluate(env,300)")
compile(code,str(worker),'exec');worker.write_text(code)
environment=H/'harness/environments.py';code=environment.read_text()
code=code.replace('        self.env=load_environment()',"        self.env=load_environment()\n        from clipper_guard import install,ensure_permissions\n        install()\n        if 'clipper' in self.spec.get('apps',[]):ensure_permissions(self.env.controller)")
code=code.replace('        self.env.reset(go_home=True)',"        if 'clipper' in self.spec.get('apps',[]):\n            from android_world.env import adb_utils\n            adb_utils.get_clipboard_contents(self.env.controller)\n            (self.directory/'clipper-readiness.json').write_text(json.dumps({'passed':True,'clipboard_not_modified':True,'model_calls':0}))\n        self.env.reset(go_home=True)")
compile(code,str(environment),'exec');environment.write_text(code)
launch=H/'launch.py';code=launch.read_text().replace('suz-semantic-3bench-20261027','suz-v04-android30-20261027').replace('suz-semantic-android-','suz-v04-android-')
code=code.replace("mem_limit='8g', nano_cpus=6_000_000_000", "mem_limit='6g', nano_cpus=3_000_000_000")
code=code.replace("CAMPAIGN / 'accounting'", "CAMPAIGN / 'accounting'")
compile(code,str(launch),'exec');launch.write_text(code)
# Use three staggered boot slots; all 30 tasks may solve concurrently.
guard=H/'runtime_guard.py';code=guard.read_text();code += '''
_shared_startup_slot=startup_slot
@contextlib.contextmanager
def startup_slot(label):
    root=Path(__file__).resolve().parents[2]/'boot-locks';root.mkdir(exist_ok=True)
    lock=None
    while lock is None:
        for i in range(3):
            candidate=(root/str(i)).open('a')
            try:fcntl.flock(candidate,fcntl.LOCK_EX|fcntl.LOCK_NB);lock=candidate;break
            except BlockingIOError:candidate.close()
        if lock is None:time.sleep(1)
    try:
        with _shared_startup_slot(label):yield
    finally:lock.close()
''';compile(code,str(guard),'exec');guard.write_text(code)
files={p.relative_to(N/'SUZ').as_posix():sha(p) for p in (N/'SUZ').rglob('*') if p.is_file() and '__pycache__' not in p.parts and p.suffix!='.pyc'}
save(N/'source-lock.json',dict(files=files));save(H/'source-lock.json',dict(files=files))
accounting=N/'accounting';accounting.mkdir(exist_ok=True);accounting.chmod(0o2770)
spec=importlib.util.spec_from_file_location('new_budget',N/'SUZ/python/shared_budget.py');module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)
module.SharedBudget(dict(path=str(accounting/'budget.sqlite'),bucket='initialization-only',total_limit_cny=240,bucket_limit_cny=8))
for path in accounting.rglob('*'):
 path.chmod(0o2770 if path.is_dir() else 0o660)
save(N/'experiment.json',dict(authorized=True,authorization='User explicitly requested repair and 30 fully parallel tasks, 2026-10-27',
 total_tasks=30,total_budget_cny=240,task_budget_cny=8,parallel_tasks=30,boot_slots=3,cpu_only=True,gpt_scheduler=False,
 model=cfg['solver_model'],method_version='SUZ 0.4.0 with repaired infrastructure',old_queues_remain_stopped=True))
save(N/'build-receipt.json',dict(time=time.time(),source_files=len(files),tasks=30,model_calls=0,prepared=True,
 retained_server_accounting_sha256=sha(N/'SUZ/python/shared_budget.py'),source_lock_sha256=sha(N/'source-lock.json')))
print(json.dumps(dict(root=str(N),tasks=30,source_files=len(files),model_calls=0,total_budget_cny=240)))
