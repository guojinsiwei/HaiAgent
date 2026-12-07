"""Independent stability release, existing cohort and cumulative accounting."""
from pathlib import Path
import ast,hashlib,json,os,shutil,sys,tarfile,time
P=Path('/data/share/lizh639');OLD=P/'kam-matched100-20261029';REPAIR=P/'kam-repair-run-20261029';N=P/'kam-stability-rollout-20261029';S=N/'SUZ'
def read(p):
    try:return json.loads(p.read_text())
    except (OSError,ValueError):return {}
def save(p,v):p.parent.mkdir(parents=True,exist_ok=True);p.write_text(json.dumps(v,indent=2))
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
assert read(N/'history/stop-old.json').get('completed_at')
assert not S.exists(),'Candidate already prepared: inspect instead of overwrite'
archive=Path('/tmp/kam-stability-code-20261029-1906.tar.gz')
assert sha(archive)=='2730b695402e7be17fa4effa7393d3560dcc8fecc4d13ac8bd6dd9ec4e528e9e'
S.mkdir()
with tarfile.open(archive) as t:t.extractall(S,filter='data')
for name in ['control','logs','gates','preflight-logs']:(N/name).mkdir(exist_ok=True)
(N/'accounting').symlink_to(OLD/'accounting',target_is_directory=True)
for name in ['jobs.json','evaluation-cohort-v2.json','webarena-verified-full.json','run_job.py','release_gate.py','record_archive.py','preflight_web_grader.py','runtime_preflight.py']:
    shutil.copy2(OLD/name,N/name)
sys.path.insert(0,str(S))
from python.runtime_policy import stability_profile
from scripts.stage_critic_release import UPDATES
from scripts.prepare_stability_gates import prepare
admission=prepare(N/'control/admission',model_limit=6,controller_limit=2)
for pool in (N/'control/admission').iterdir():
    if pool.is_dir():
        pool.chmod(0o777)
        for f in pool.iterdir():f.chmod(0o666)
def replace_class(source,replacement):
    node=next(n for n in ast.parse(source).body if isinstance(n,ast.ClassDef) and n.name=='VerifiedBrowser')
    lines=source.splitlines(keepends=True)
    return ''.join(lines[:node.lineno-1])+replacement+''.join(lines[node.end_lineno:])
prior=(OLD/'environments/webarena_verified/harness/web_worker.py').read_text()
node=next(n for n in ast.parse(prior).body if isinstance(n,ast.ClassDef) and n.name=='VerifiedBrowser')
login=''.join(prior.splitlines(keepends=True)[node.lineno-1:node.end_lineno])
worker=replace_class((S/'integrations/webarena_verified/web_worker.py').read_text(),login)
worker=worker.replace("cfg.update(transport_gate_directory='/transport-gate',", "cfg.update(transport_gate_directory='/transport-gate/model',controller_gate_directory='/transport-gate/controller',")
compile(worker,'web_worker.py','exec')
(S/'integrations/webarena_verified/web_worker.py').write_text(worker)
save(N/'worker-assembly.json',{'login_source':str(OLD/'environments/webarena_verified/harness/web_worker.py'),
    'login_class_sha256':hashlib.sha256(login.encode()).hexdigest(),'worker_sha256':hashlib.sha256(worker.encode()).hexdigest()})
summary={}
for b in ['osworld','webarena_verified']:
    src=OLD/'environments'/b;dst=N/'environments'/b;dst.mkdir(parents=True)
    for p in src.iterdir():
        if p.name in ['runs','preflights','preflight','SUZ','__pycache__','runtime-ready.json','grader-ready.json','source-lock.json']:continue
        target=dst/p.name
        if p.is_symlink():target.symlink_to(p.resolve(),target_is_directory=p.is_dir())
        elif p.is_dir() and p.name not in ['tasks','harness']:target.symlink_to(p.resolve(),target_is_directory=True)
        elif p.is_dir():shutil.copytree(p,target,ignore=shutil.ignore_patterns('__pycache__','*.pyc'))
        else:shutil.copy2(p,target)
    (dst/'SUZ').symlink_to(S,target_is_directory=True)
    for p in dst.rglob('*.py'):
        if p.is_symlink() or any(parent.is_symlink() for parent in p.parents if parent!=dst):continue
        p.write_text(p.read_text().replace(OLD.name,N.name))
    cfg=read(dst/'model-config.json');before=dict(cfg)
    cfg.update(UPDATES);cfg=stability_profile(cfg);cfg.update(admission)
    for k in ['solver_model','role_model','base_url','budget_cny','max_steps','max_requests','max_seconds','input_cny_per_million','output_cny_per_million']:
        assert cfg[k]==before[k],k
    save(dst/'model-config.json',cfg)
    guard=dst/'runtime_guard.py';text=guard.read_text()
    text='\n'.join("CONTROL=Path("+repr(str(N/'control/environment-start'))+")" if line.startswith('CONTROL=Path(') else line for line in text.splitlines())+'\n'
    text=text.replace('for index in range(1):','for index in range(2):')
    guard.write_text(text)
    if b=='osworld':
        env=dst/'environment.py';env.write_text(env.read_text().replace("'experiment':'osworld-cpu-ram-r13-20261028'","'experiment':'"+N.name+"'"))
    else:
        (dst/'harness/web_worker.py').write_text(worker)
        launch=dst/'launch.py';text=launch.read_text()
        old="str(Path('/data/share/lizh639/transport-gate-r18-20261028'))"
        assert text.count(old)==1
        launch.write_text(text.replace(old,"str(CAMPAIGN/'control/admission')"))
    summary[b]={k:cfg.get(k) for k in ['request_timeout','connect_timeout','first_response_timeout','stream_idle_timeout','controller_rpc_timeout','max_billable_output_tokens','hld_controls','route_execution','structured_context']}
jobs=read(N/'jobs.json');state=read(OLD/'queue-state.json');selected=[];preserved=[]
for i,j in enumerate(jobs):
    attempts=[]
    for root in [OLD,REPAIR]:
        result=root/'environments'/j['benchmark']/'runs/suz'/j['task']/'result.json'
        if result.exists():attempts.append({'path':str(result),'sha256':sha(result),'result':read(result)})
    passed=any(isinstance(a['result'].get('official_score'),(int,float)) and a['result']['official_score']>=1 for a in attempts)
    stage=state.get('rows',{}).get(str(i),{}).get('stage')
    fault=any(any(x in str(a['result'].get('agent_status','')) for x in ['token bound','critic_recovery_protocol','transport failed','controller unavailable']) or a['result'].get('error') or a['result'].get('grading_error') for a in attempts)
    reason='unfinished' if stage in ['pending','interrupted_by_upgrade','running'] else 'engineering_retry'
    row={'job':i,'benchmark':j['benchmark'],'task':j['task'],'prior_attempts':attempts,'reason':reason}
    if not passed and (stage in ['pending','interrupted_by_upgrade','running'] or fault):selected.append(row)
    else:preserved.append({'job':i,'passed':passed,'prior_attempts':attempts})
selected.sort(key=lambda r:(r['reason']!='unfinished',r['job']))
save(N/'rollout-plan.json',{'created':time.time(),'selected':selected,'preserved':preserved,'original_cohort':str(OLD/'jobs.json'),
    'shared_accounting':str((N/'accounting').resolve()),'total_limit_cny':800,'bucket_limit_cny':8,'fresh_environments':True,'copy_prior_agent_context':False})
save(N/'control/concurrency.json',{'max_active':12,'osworld':6,'webarena_verified':6,'model_requests':6,'controller_startups':2,'environment_startups':2})
save(N/'experiment.json',{'authorized':True,'method':'KaM stability','created':time.time(),'cohort_tasks':100,'selected':len(selected),
    'total_budget_cny':800,'per_task_cny':8,'all_historical_charges_retained':True,'cpu_only':True,'max_active':12,'new_version_separate_results':True})
save(N/'prepared.json',{'prepared':True,'paid_calls_started':False,'selected':len(selected),'preserved':len(preserved),'config':summary})
print(json.dumps(read(N/'prepared.json')))
