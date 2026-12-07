"""Prepare an independent matched100 round; never alter old jobs or ledgers."""
from pathlib import Path
import hashlib
import importlib.util
import json
import os
import shutil
import sys
import time

P=Path('/data/share/lizh639')
N=P/'suz-v05-matched100-20261028'
OLD=P/'suz-r17-20261028'
Q=P/'suz-two-bench-unbounded-20261027'
assert (N/'validation/offline.json').exists()
assert not (N/'environments').exists(), 'Existing campaign must be inspected, not overwritten'

def write(path,value):
    path.parent.mkdir(parents=True,exist_ok=True)
    path.write_text(json.dumps(value,ensure_ascii=False,indent=2))

for folder in ['accounting','control','logs','gates','archives','snapshots']:
    (N/folder).mkdir(exist_ok=True)
secret=P/'suz-osworld20-20261023/secrets'
assert secret.exists() and not (N/'secrets').exists()
(N/'secrets').symlink_to(secret.resolve(),target_is_directory=True)
ignore=shutil.ignore_patterns('runs','preflights','preflight','__pycache__','queue.lock','STOP','STOP_DISPATCH','*.log')
for bench in ['osworld','webarena_verified']:
    src=OLD/'environments'/bench;dst=N/'environments'/bench
    shutil.copytree(src,dst,symlinks=True,ignore=ignore)
    for name in ['SUZ','secrets']:
        f=dst/name
        if f.is_symlink():
            f.unlink();f.symlink_to(N/name,target_is_directory=True)
    for f in dst.rglob('*'):
        if f.is_symlink() or not f.is_file() or f.suffix not in ['.py','.json']:continue
        # Only campaign-local metadata is rebased. Immutable VM, official task,
        # assets, shared startup locks and provider credentials retain originals.
        text=f.read_text()
        text=text.replace(str(OLD),str(N))
        if f.name=='common.py':text=text.replace("'total_limit_cny':1200","'total_limit_cny':800")
        if f.name=='web_worker.py':
            text=text.replace("total_limit_cny=1200","total_limit_cny=800")
            text=text.replace("provider_hold_file='/control/provider-hold.json',provider_key_file='/secret/api-key'",
                              "provider_hold_file='/provider-control/provider-hold.json',provider_key_file='/provider-secret/api-key'")
        if f.name=='launch.py' and bench=='webarena_verified':
            marker="str(CAMPAIGN/'control'):{'bind':'/control','mode':'rw'}"
            assert marker in text
            text=text.replace(marker,marker+",str(Path('/data/share/lizh639/suz-two-bench-unbounded-20261027/control')):{'bind':'/provider-control','mode':'rw'},str(SECRET.parent.resolve()):{'bind':'/provider-secret','mode':'ro'}")
        if f.name=='runtime_preflight.py':
            text=text.replace("'0.4.0'","'0.5.0'")
            text=text.replace("'test_role_upgrade.py'","'test_adaptive_recovery.py'")
        f.write_text(text)
    cfgfile=dst/'model-config.json';cfg=json.loads(cfgfile.read_text())
    cfg.update(adaptive_recovery=True,active_verification=True,route_feedback=True,
               monitor_every=4,route_window=12,role_max_tokens=8192,role_reasoning_effort='low',
               budget_cny=8,max_steps=2**53-1,max_requests=2**53-1,max_seconds=2**53-1,
               provider_hold_file=str(Q/'control/provider-hold.json'))
    cfg['shared_budget']=dict(path=str(N/'accounting/budget.sqlite'),bucket='configured-per-task',total_limit_cny=800,bucket_limit_cny=8)
    write(cfgfile,cfg)
for name in ['run_job.py','release_gate.py','record_archive.py','preflight_web_grader.py','runtime_preflight.py','webarena-verified-full.json']:
    src=OLD/name
    text=src.read_text().replace(str(OLD),str(N))
    if name=='runtime_preflight.py':
        text=text.replace("'0.4.0'","'0.5.0'").replace("'test_role_upgrade.py'","'test_adaptive_recovery.py'")
    (N/name).write_text(text)

# Same task IDs, public instructions, seeds and evaluator files as the old round.
selected=[j for j in json.loads((Q/'comparison-jobs.json').read_text()) if j['method']=='suz']
assert len(selected)==100
oldjobs=json.loads((OLD/'jobs.json').read_text())
jobs=[]
for j in selected:
    old=oldjobs[j['source_job']]
    assert (old['benchmark'],old['task'])==(j['benchmark'],j['task'])
    jobs.append({**old,'prior_source_job':j['source_job'],'evaluation_revision':'SUZ-v0.5-fresh800'})
assert len({(j['benchmark'],j['task']) for j in jobs})==100
write(N/'jobs.json',jobs)
write(N/'evaluation-cohort-v2.json',dict(selected_jobs={b:[i for i,j in enumerate(jobs) if j['benchmark']==b] for b in ['osworld','webarena_verified']},same_frozen_tasks_as=str(Q/'comparison-jobs.json')))
write(N/'experiment.json',dict(authorized=True,authorized_by='User confirmed independent 800 CNY, 8 CNY per trial; 2026-10-28',
    benchmarks=['osworld','webarena_verified'],tasks_per_benchmark=50,per_task_cumulative_cny=8,total_budget_cny=800,
    independent_ledger=str(N/'accounting/budget.sqlite'),method_version='SUZ 0.5.0',cpu_only=True,gpt_scheduler=False,
    concurrency=32,global_with_prior_round=48,no_task_step_or_wall_cutoff=True,
    task_selection='same frozen matched50 per benchmark; no prior answers or traces supplied'))
write(N/'control/concurrency.json',dict(max_active=32,osworld=12,webarena_verified=20,global_with_prior_round=48,cold_start=1))

root=N/'SUZ';files={}
for f in root.rglob('*'):
    rel=f.relative_to(root)
    if any(x in ['runs','__pycache__','node_modules','.test-tmp','.git'] for x in rel.parts):continue
    if f.is_file():files[str(rel)]=hashlib.sha256(f.read_bytes()).hexdigest()
write(N/'source-lock.json',dict(files=files,version='0.5.0',time=time.time()))
shutil.copyfile(N/'source-lock.json',N/'environments/webarena_verified/source-lock.json')

# Initialize exactly the new authorized ledger; no old charges or allowances copied.
sys.path.insert(0,str(root))
from python.shared_budget import SharedBudget
SharedBudget(dict(path=str(N/'accounting/budget.sqlite'),bucket='initialization-no-calls',total_limit_cny=800,bucket_limit_cny=8))
for b in ['osworld','webarena_verified']:
    cfg=json.loads((N/'environments'/b/'model-config.json').read_text())
    assert cfg['shared_budget']['total_limit_cny']==800 and cfg['budget_cny']==8 and cfg['adaptive_recovery']
    assert cfg['max_steps']==cfg['max_requests']==cfg['max_seconds']==2**53-1

write(N/'validation/preparation.json',dict(passed=True,time=time.time(),tasks=100,model_calls=0,
     independent_budget=True,source_files=len(files),secrets_displayed=False,old_running_jobs_untouched=True))
print(json.dumps(dict(prepared=True,root=str(N),tasks=100,budget=800,per_task=8,source_files=len(files))))
