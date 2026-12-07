from pathlib import Path
import json,shutil,time
P=Path('/data/share/lizh639');O=P/'kam-yz-engineering-rerun-20261029';N=P/'kam-yz-login-repair-20261030'
assert not N.exists(),'Candidate already exists; inspect it'
N.mkdir();shutil.copytree(O/'SUZ',N/'SUZ',symlinks=True,ignore=shutil.ignore_patterns('__pycache__','*.pyc'))
for name in ['logs','gates','preflight-logs','history','control']:(N/name).mkdir()
(N/'accounting').symlink_to((O/'accounting').resolve(),target_is_directory=True)
for name in ['admission','environment-start']:(N/'control'/name).symlink_to(O/'control'/name,target_is_directory=True)
# /control is bind-mounted alone. Absolute host symlinks cannot resolve there.
# Keep an explicit authorized snapshot; admission checks it against the ledger.
shutil.copy2(O/'control/task-budget-overrides.json',N/'control/task-budget-overrides.json')
shutil.copy2(O/'control/concurrency.json',N/'control/concurrency.json')
for name in ['jobs.json','evaluation-cohort-v2.json','webarena-verified-full.json','run_job.py','release_gate.py','record_archive.py','preflight_web_grader.py','runtime_preflight.py']:
    shutil.copy2(O/name,N/name)
for b in ['osworld','webarena_verified']:
    src=O/'environments'/b;dst=N/'environments'/b;dst.mkdir(parents=True)
    for p in src.iterdir():
        if p.name in ['runs','preflights','preflight','SUZ','__pycache__','runtime-ready.json','grader-ready.json','source-lock.json']:continue
        target=dst/p.name
        if p.is_symlink():target.symlink_to(p.resolve(),target_is_directory=p.is_dir())
        elif p.is_dir() and p.name not in ['tasks','harness']:target.symlink_to(p.resolve(),target_is_directory=True)
        elif p.is_dir():shutil.copytree(p,target,ignore=shutil.ignore_patterns('__pycache__','*.pyc'))
        else:shutil.copy2(p,target)
    (dst/'SUZ').symlink_to(N/'SUZ',target_is_directory=True)
    for p in dst.rglob('*.py'):
        if p.is_symlink() or any(parent.is_symlink() for parent in p.parents if parent!=dst):continue
        p.write_text(p.read_text().replace(O.name,N.name))
    p=dst/'model-config.json';cfg=json.loads(p.read_text())
    for key in ['transport_gate_directory','controller_gate_directory']:
        if key in cfg:cfg[key]=cfg[key].replace(O.name,N.name)
    p.write_text(json.dumps(cfg,indent=2))
(N/'prepared.json').write_text(json.dumps({'parent':str(O),'paid_calls_started':False,'time':time.time()}))
experiment=json.loads((O/'experiment.json').read_text());assert experiment['authorized'] is True
experiment.update(parent_root=str(O),created=time.time())
(N/'experiment.json').write_text(json.dumps(experiment,indent=2))
print(str(N))
