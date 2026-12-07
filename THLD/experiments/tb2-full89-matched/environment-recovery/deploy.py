from pathlib import Path
import hashlib,json,os,shutil,subprocess
R=Path(__file__).resolve().parent;P=R.parent
assert not (R/'VERIFIED.json').exists()
profile=json.loads((P/'ready.json').read_text())
for name,digest in profile['deployment_sha256'].items():assert hashlib.sha256((P/name).read_bytes()).hexdigest()==digest,name
for name in ['runtime.tar.gz','ready.json','entry.mjs']:
    os.link(P/name,R/name)
agents=(P/'agents.py').read_text().replace('timeout_sec=30','timeout_sec=120')
assert agents.count('timeout_sec=120')==3
(R/'agents.py').write_text(agents)
entry=(P/'entry_harbor.py').read_text().replace('from harbor.cli.main import app','from environment_start import install as install_environment_start\ninstall_environment_start(Trial,DockerEnvironment)\nfrom harbor.cli.main import app')
(R/'entry_harbor.py').write_text(entry)
shutil.copy2(P/'worker.py',R/'worker.py')
for name in ['logs','state']:(R/name).mkdir(exist_ok=True)
repairs=['headless-terminal','build-cython-ext','extract-moves-from-video','tune-mjcf','count-dataset-tokens']
proof=[]
containers=[json.loads(line) for line in subprocess.check_output(['docker','ps','-a','--format','json'],text=True,timeout=30).splitlines()]
for task in repairs:
    old=json.loads((P/'state'/f'{task}.json').read_text());assert old.get('engineering_failure')
    assert not (P/'jobs'/('thld-'+task)).exists()
    trials=list((P/'preflight-02'/('preflight-02-'+task)).glob('*/config.json'))
    for config in trials:
        life=json.loads((config.parent/'lifecycle.json').read_text());assert life['stage']=='cleanup_succeeded' and not life['failures']
        project=config.parent.name.lower()+'__env'
        assert not any(c['Names'].startswith(project+'-') for c in containers),(task,project)
    if not trials:
        assert 'Docker daemon is not running' in (P/('preflight-02-'+task+'.log')).read_text()
    proof.append(dict(task=task,model_calls=0,prior_state=old,cleanup_verified=True,native_trials=[str(p.parent) for p in trials]))
(R/'REQUEUE-PROOF.json').write_text(json.dumps(proof,indent=2))
print(json.dumps(dict(deployed=True,repair_tasks=repairs,paid_calls=0,runtime_unchanged=True)))
