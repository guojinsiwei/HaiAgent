"""Freeze the repaired Verified runner around the new five-role source."""
import hashlib,json,shutil
from pathlib import Path
R=Path(__file__).resolve().parent
B=R.parent/'opencua-baseline-516-20261026'
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def replace(s,old,new):
    assert old in s,old
    return s.replace(old,new)
def save(p,v):p.write_text(json.dumps(v,ensure_ascii=False,indent=2))
def main():
    source=B/'webarena_verified-repair2';root=R/'environments/webarena_verified'
    assert not root.exists(),'Preserve existing deployment'
    root.mkdir(parents=True)
    for name in ['runs','logs','preflights']:(root/name).mkdir()
    shutil.copytree(source/'harness',root/'harness',ignore=shutil.ignore_patterns('__pycache__','*.pyc'))
    shutil.copy2(source/'runtime_guard.py',root/'runtime_guard.py')
    shutil.copy2(R/'runtime_preflight.py',root/'harness/runtime_preflight.py')
    shutil.copy2(R/'source-lock.json',root/'source-lock.json')
    for name in ['SUZ']:(root/name).symlink_to(R/name,target_is_directory=True)
    (root/'sites').symlink_to((source/'sites').resolve(),target_is_directory=True)
    shutil.copy2(R/'model-config.json',root/'model-config.json')
    shutil.copy2(B/'webarena-verified-full.json',R/'webarena-verified-full.json')
    manifest=json.loads((R/'cohorts/webarena_verified/manifest.json').read_text())
    assert len(manifest['tasks'])==50
    for row in manifest['tasks']:
        p=R/'cohorts/webarena_verified'/row['path'];assert sha(p)==row['sha256']
        dst=root/row['path'];dst.parent.mkdir(exist_ok=True);shutil.copy2(p,dst)
    save(root/'task-manifest.json',manifest)
    original=B/'queue_web_repair2.py';text=original.read_text()
    text=replace(text,"ROOT=Path(__file__).resolve().parent/'webarena_verified-repair2';CAMPAIGN=ROOT.parent",
        "ROOT=Path(__file__).resolve().parent;CAMPAIGN=ROOT.parents[1]")
    text=replace(text,"sys.path.insert(0,str(CAMPAIGN));", "sys.path.append("+repr(str(B))+");sys.path.insert(0,str(CAMPAIGN));")
    text=text.replace("'experiment':'opencua-baseline-516-20261026'","'experiment':'suz-semantic-3bench-20261027'")
    text=text.replace("'opencua516-web-'","'suz-sem50-web-'")
    text=text.replace("'runs/opencua_baseline'","'runs/suz'")
    text=replace(text,"network=network.name,volumes=volumes,", "network=network.name,volumes=volumes,mounts=[docker.types.Mount('/campaign/SUZ',str(CAMPAIGN/'SUZ'),type='bind',read_only=True),docker.types.Mount('/opt/SUZ',str(CAMPAIGN/'SUZ'),type='bind',read_only=True)],")
    # The orchestrator selects only from the frozen 50-task manifest.
    text=text[:text.index('\ndef main():')]+'''
if __name__=='__main__':
    import argparse
    p=argparse.ArgumentParser();p.add_argument('--task',required=True);p.add_argument('--preflight',action='store_true');a=p.parse_args()
    task=(ROOT/a.task).resolve()
    allowed={(ROOT/r['path']).resolve() for r in json.loads((ROOT/'task-manifest.json').read_text())['tasks']}
    assert task in allowed
    result=trial(task,a.preflight);print(json.dumps(result),flush=True)
    if result.get('stage')!=('preflight_passed' if a.preflight else 'completed'):raise SystemExit(1)
'''
    compile(text,str(root/'launch.py'),'exec');(root/'launch.py').write_text(text)
    worker=root/'harness/web_worker.py';text=worker.read_text()
    text=replace(text,'verify_runtime(out)',"verify_runtime(out/'runtime')")
    text=replace(text,"mode='opencua_baseline'","mode='suz'")
    text=replace(text,"bucket='webarena_verified/opencua_baseline/'","bucket='webarena_verified/suz/'")
    text=replace(text,'total_limit_cny=4128','total_limit_cny=1200')
    compile(text,str(worker),'exec');worker.write_text(text)
    save(root/'build-provenance.json',dict(runtime_root=str(source),launch_source_sha256=sha(original),source_lock_sha256=sha(R/'source-lock.json'),task_count=50,total_budget_cny=1200,per_task_cny=8,cpu_only=True,model_calls=0))
    print(json.dumps(dict(environment_root=str(root),tasks=50,model_calls=0)))
if __name__=='__main__':main()
