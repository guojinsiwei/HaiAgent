"""Create independent KaM CPU campaign. Does not start model requests."""
from pathlib import Path
import ast,hashlib,json,os,shutil,sys,tarfile,time
P=Path('/data/share/lizh639');OLD=P/'suz-planner-evidence100-20261028';N=P/'kam-matched100-20261029'
def read(p):return json.loads(p.read_text())
def save(p,x):p.parent.mkdir(parents=True,exist_ok=True);p.write_text(json.dumps(x,indent=2,ensure_ascii=False))
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
assert not N.exists(),'Never overwrite an existing campaign'
N.mkdir();S=N/'SUZ';S.mkdir()
with tarfile.open(P/'kam-code-20261029.tar.gz') as t:t.extractall(S,filter='data')
for f in ['control','logs','gates','accounting','history','preflight-logs']:(N/f).mkdir()
for f in ['jobs.json','evaluation-cohort-v2.json','webarena-verified-full.json','record_archive.py','run_job.py','release_gate.py','preflight_web_grader.py','runtime_preflight.py','dispatch.py']:
    shutil.copy2(OLD/f,N/f)
for f in ['jobs.json','queue-state.json','status.json','source-lock.json','release-lock.json','experiment.json']:
    if (OLD/f).exists():shutil.copy2(OLD/f,N/'history'/('old-'+f))
jobs=read(N/'jobs.json');assert len(jobs)==100 and sum(j['benchmark']=='osworld' for j in jobs)==50
assert sha(N/'jobs.json')==sha(OLD/'jobs.json')
oldworker=OLD/'environments/webarena_verified/harness/web_worker.py'
text=oldworker.read_text();lines=text.splitlines(keepends=True)
cl=next(n for n in ast.parse(text).body if isinstance(n,ast.ClassDef) and n.name=='VerifiedBrowser')
server_class=''.join(lines[cl.lineno-1:cl.end_lineno])
template=(S/'web_worker.template.py').read_text();assert template.count('# SERVER_LOCAL_VERIFIED_BROWSER')==1
worker=template.replace('# SERVER_LOCAL_VERIFIED_BROWSER',server_class)
compile(worker,'web_worker.py','exec')
dest=S/'integrations/webarena_verified/web_worker.py';dest.parent.mkdir(parents=True);dest.write_text(worker)
save(N/'worker-assembly.json',dict(server_login_source=str(oldworker),server_login_class_sha256=hashlib.sha256(server_class.encode()).hexdigest(),template_sha256=sha(S/'web_worker.template.py'),result_sha256=sha(dest)))
updates=dict(critic_backend='agent_eval_refine_km',hld_critic=True,reliable_evidence=True,planner_contract=True,active_verification=True,adaptive_recovery=True,method_display_name='KaM')
config_summary={}
for b in ['osworld','webarena_verified']:
    src=OLD/'environments'/b;dst=N/'environments'/b;dst.mkdir(parents=True)
    for p in src.iterdir():
        if p.name in ['runs','preflights','preflight','SUZ','__pycache__','runtime-ready.json','grader-ready.json']:continue
        if p.is_symlink():(dst/p.name).symlink_to(p.resolve())
        elif p.is_dir():shutil.copytree(p,dst/p.name,ignore=shutil.ignore_patterns('__pycache__'))
        else:shutil.copy2(p,dst/p.name)
    (dst/'SUZ').symlink_to(S)
    for p in dst.rglob('*.py'):
        if any(parent.is_symlink() for parent in p.parents if parent!=dst):continue
        txt=p.read_text();txt=txt.replace(OLD.name,N.name);p.write_text(txt)
    cfg=read(dst/'model-config.json');before=dict(cfg)
    assert not any(k in cfg for k in ['api_key','password','token'])
    cfg.update(updates,budget_cny=8)
    cfg['gui_sync']={**cfg.get('gui_sync',{}),'enabled':True,'keyframes':True}
    save(dst/'model-config.json',cfg)
    config_summary[b]={k:cfg.get(k) for k in ['solver_model','role_model','base_url','max_steps','max_requests','max_seconds','max_output_tokens','role_max_tokens','transport','critic_backend']}
    for k in ['solver_model','role_model','base_url','max_steps','max_requests','max_seconds','max_output_tokens','role_max_tokens']:
        assert cfg.get(k)==before.get(k),k
    if b=='webarena_verified':shutil.copy2(dest,dst/'harness/web_worker.py')
save(N/'config-summary.json',config_summary)
save(N/'experiment.json',dict(method='KaM',authorized=True,created=time.time(),tasks=100,benchmarks={'osworld':50,'webarena_verified':50},total_budget_cny=800,per_task_cny=8,all_roles_included=True,cpu_only=True,max_active=30,historical_source=str(OLD),critic='Agent-Eval-Refine adapted screenshot evaluator',upstream_commit='0eef6eba80d91d99d99133c319f464d7adf47abe',cross_task_memory=False,cohort_sha256=sha(N/'jobs.json')))
save(N/'control/concurrency.json',dict(max_active=30,osworld=15,webarena_verified=15,global_with_prior_round=48))
sys.path.insert(0,str(S));from python.shared_budget import SharedBudget
for j in jobs:
    b=SharedBudget(dict(path=str(N/'accounting/budget.sqlite'),bucket=j['benchmark']+'/suz/'+j['task'],total_limit_cny=800,bucket_limit_cny=8))
    if b._db:b._db.close()
save(N/'prepared.json',dict(prepared=True,started=False,paid_calls=0,root=str(N),config=config_summary))
print(json.dumps(read(N/'prepared.json')))
