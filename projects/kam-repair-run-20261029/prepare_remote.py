"""Prepare a new repair release only. Never edit active source or trial folders."""
from pathlib import Path
import hashlib,json,shutil,tarfile,time,os
P=Path('/data/share/lizh639');OLD=P/'kam-matched100-20261029';N=P/'kam-repair-run-20261029'
def read(p):
    try:return json.loads(p.read_text())
    except (OSError,ValueError):return {}
def save(p,x):p.parent.mkdir(parents=True,exist_ok=True);p.write_text(json.dumps(x,indent=2))
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
assert not N.exists(),'Repair release exists: inspect instead of overwriting'
jobs=read(OLD/'jobs.json');state=read(OLD/'queue-state.json');selected=[];skipped_pass=[]
for i,j in enumerate(jobs):
    d=OLD/'environments'/j['benchmark']/'runs/suz'/j['task'];r=read(d/'result.json')
    s=str(r.get('agent_status',''))
    if not any(t in s for t in ('token bound','critic_recovery_protocol','transport failed','controller unavailable')):continue
    if isinstance(r.get('official_score'),(int,float)) and r['official_score']>=1:skipped_pass.append(i);continue
    if state.get('rows',{}).get(str(i),{}).get('stage') in ('running','pending'):continue
    selected.append(dict(job=i,benchmark=j['benchmark'],task=j['task'],prior_result=str(d/'result.json'),prior_result_sha256=sha(d/'result.json'),prior_status=s))
assert selected,'No completed nonpassing engineering failures'
N.mkdir();shutil.copytree(OLD/'SUZ',N/'SUZ',ignore=shutil.ignore_patterns('__pycache__','*.pyc'))
with tarfile.open(P/'kam-repair-patch-20261029.tar.gz') as archive:
    manifest=json.load(archive.extractfile('patch-manifest.json'))
    for name,hashes in manifest.items():
        target=N/'SUZ'/name
        if hashes['before'] is not None:assert sha(target)==hashes['before'],name
        raw=archive.extractfile(name).read();assert hashlib.sha256(raw).hexdigest()==hashes['after']
        target.parent.mkdir(parents=True,exist_ok=True);target.write_bytes(raw)
save(N/'patch-manifest.json',manifest)
for name in ['control','logs','gates','history','preflight-logs']:(N/name).mkdir()
(N/'accounting').symlink_to(OLD/'accounting',target_is_directory=True)
for name in ['jobs.json','evaluation-cohort-v2.json','webarena-verified-full.json','run_job.py','release_gate.py','record_archive.py','preflight_web_grader.py','runtime_preflight.py']:
    shutil.copy2(OLD/name,N/name)
for bench in ('osworld','webarena_verified'):
    src=OLD/'environments'/bench;dst=N/'environments'/bench;dst.mkdir(parents=True)
    for item in src.iterdir():
        if item.name in ('runs','preflights','preflight','SUZ','__pycache__','runtime-ready.json','grader-ready.json'):continue
        target=dst/item.name
        if item.is_dir() and item.name!='harness':target.symlink_to(item.resolve(),target_is_directory=True)
        elif item.is_symlink():target.symlink_to(item.resolve())
        elif item.is_dir():shutil.copytree(item,target,ignore=shutil.ignore_patterns('__pycache__'))
        else:shutil.copy2(item,target)
    (dst/'SUZ').symlink_to(N/'SUZ',target_is_directory=True)
    for code in dst.rglob('*.py'):
        if code.is_symlink() or any(q.is_symlink() for q in code.parents if q!=dst):continue
        code.write_text(code.read_text().replace(OLD.name,N.name))
    cfg=read(dst/'model-config.json');before=dict(cfg)
    cfg.update(max_billable_output_tokens=131072,controller_rpc_timeout=120)
    save(dst/'model-config.json',cfg)
    for k in ('max_steps','max_requests','max_seconds','initial_output_tokens','max_output_tokens','solver_model','role_model','base_url','budget_cny'):
        assert cfg.get(k)==before.get(k),k
save(N/'repair-plan.json',dict(created=time.time(),original_root=str(OLD),selected=selected,skipped_passed=skipped_pass,
    cumulative_per_task_cny=8,cumulative_campaign_cny=800,shared_accounting=str((N/'accounting').resolve()),
    paid_calls_started=False,cpu_only=True,from_original_task_no_hints=True,structured_context_enabled=False))
print(json.dumps(dict(prepared=True,root=str(N),jobs=[r['job'] for r in selected],skipped_passed=skipped_pass,paid_calls=0)))
