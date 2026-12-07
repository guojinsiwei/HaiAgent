"""Build an isolated OSWorld arm from the currently repaired CPU runtime.

Preparation only: this script never starts a VM or sends a model request.
Existing campaign runs, source checkouts, credentials and readiness files are not copied.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import uuid

DEFAULT_ROOT=Path('/data/share/lizh639/suz-semantic-3bench-20261027')
DEFAULT_RUNTIME=Path('/data/share/lizh639/opencua-baseline-516-20261026/osworld-repair2')
RUNTIME_FILES=('environment.py','worker.py','grading_cache.py','cache_assets.py',
               'desktop_ready.py','network_gate.py','runtime_guard.py')

COMMON='''"""Frozen five-role SUZ source and independent OSWorld accounting."""
import hashlib,json
from pathlib import Path
ROOT=Path(__file__).resolve().parent
CAMPAIGN=ROOT.parent.parent
SOURCE=CAMPAIGN/'SUZ'

def source_hash():
    h=hashlib.sha256()
    lock=json.loads((CAMPAIGN/'source-lock.json').read_text())['files']
    for name,expected in sorted(lock.items()):
        relative=Path(name)
        if relative.is_absolute() or '..' in relative.parts:raise ValueError('Invalid source-lock path')
        data=(SOURCE/relative).read_bytes()
        if hashlib.sha256(data).hexdigest()!=expected:raise RuntimeError('Frozen SUZ source changed: '+name)
        h.update(name.encode());h.update(data)
    return h.hexdigest()

def deployment_hash():
    h=hashlib.sha256(source_hash().encode())
    for name in ['common.py','model-config.json','environment.py','worker.py','task-manifest.json',
                 'grading_cache.py','cache_assets.py','desktop_ready.py','network_gate.py','runtime_guard.py','preflight_os.py']:
        h.update(name.encode());h.update((ROOT/name).read_bytes())
    for name in ['runtime_preflight.py','source-lock.json']:
        h.update(('campaign/'+name).encode());h.update((CAMPAIGN/name).read_bytes())
    return h.hexdigest()

def verify_ready():
    gate=json.loads((ROOT/'runtime-ready.json').read_text())
    if not (gate['passed'] and gate['model_calls']==0 and gate['deployment_sha256']==deployment_hash()):
        raise RuntimeError('Current OSWorld deployment has no matching zero-inference readiness receipt')
    if not json.loads((CAMPAIGN/'experiment.json').read_text())['authorized']:
        raise RuntimeError('Campaign authorization missing')
    return gate

def config(task,mode,bucket=None):
    if mode!='suz':raise ValueError('This campaign runs only the five-role SUZ arm')
    base=json.loads((ROOT/'model-config.json').read_text())
    return {**base,'task_id':task,'mode':'suz','budget_cny':8,'source_sha256':source_hash(),
      'deployment_sha256':deployment_hash(),'shared_budget':{'path':str(CAMPAIGN/'accounting/budget.sqlite'),
      'bucket':'osworld/suz/'+task,'total_limit_cny':1200,'bucket_limit_cny':8}}
'''


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def write_python(path,text):
    compile(text,str(path),'exec')
    path.write_text(text,encoding='utf-8')


def checked_relative(value):
    relative=Path(value)
    if relative.is_absolute() or '..' in relative.parts:
        raise ValueError('Expected an ordinary relative path: '+str(value))
    return relative


def copy_cached_assets(source,output,task_ids):
    """Copy only manifest-verified immutable public fixtures, never prior grader outputs."""
    count=0
    for tid in task_ids:
        cached=source/'assets'/tid
        manifest=cached/'download-manifest.json'
        if not manifest.is_file():continue
        rows=json.loads(manifest.read_text())
        target=output/'assets'/tid;target.mkdir(parents=True,exist_ok=False)
        for row in rows:
            relative=checked_relative(row['file']).relative_to(Path('assets')/tid)
            original=(cached/relative).resolve()
            if not original.is_relative_to(cached.resolve()):raise ValueError('Fixture symlink escapes task cache')
            if sha(original)!=row['sha256']:raise RuntimeError('Cached public fixture checksum changed: '+str(original))
            copied=target/relative;copied.parent.mkdir(parents=True,exist_ok=True)
            shutil.copyfile(original,copied);count+=1
        shutil.copyfile(manifest,target/'download-manifest.json')
    return count


def build(root,runtime):
    root=root.resolve();runtime=runtime.resolve()
    destination=root/'environments/osworld'
    if destination.exists() or destination.is_symlink():raise FileExistsError('Existing OSWorld deployment retained: '+str(destination))
    cohort=root/'cohorts/osworld'
    manifest=json.loads((cohort/'manifest.json').read_text())
    rows=manifest['tasks']
    if len(rows)!=50 or len({r['id'] for r in rows})!=50:
        raise ValueError('Frozen OSWorld cohort must contain 50 unique tasks')
    if any(not isinstance(r['id'],str) or not re.fullmatch(r'[A-Za-z0-9_-]+',r['id']) for r in rows):
        raise ValueError('Task identity must be a plain filename component')
    for name in RUNTIME_FILES:
        if not (runtime/name).is_file():raise FileNotFoundError(runtime/name)
    # These fixes are prerequisites of the runtime being reused.
    environment=(runtime/'environment.py').read_text()
    if 'startup_slot(' not in environment or 'install_docker_reads()' not in environment:
        raise RuntimeError('Use the repaired OSWorld runtime with shared admission and read recovery')
    if 'os.chdir(ROOT/' not in environment and 'os.chdir(ROOT /' not in environment:
        raise RuntimeError('The official-grading working-directory repair is missing')
    for name in ['SUZ','source-lock.json','model-config.json','experiment.json','runtime_preflight.py','preflight_os.py']:
        if not (root/name).exists():raise FileNotFoundError(root/name)
    for name in ['.venv','OSWorld','vm']:
        if not (runtime/name).is_dir():raise FileNotFoundError(runtime/name)
    for executable in ['python','node']:
        if not (runtime/'.venv/bin'/executable).is_file():raise FileNotFoundError(runtime/'.venv/bin'/executable)
    lock=json.loads((root/'source-lock.json').read_text())['files']
    for name,expected in lock.items():
        if sha(root/'SUZ'/checked_relative(name))!=expected:raise RuntimeError('New SUZ release checksum mismatch: '+name)
    cfg=json.loads((root/'model-config.json').read_text())
    if cfg.get('solver_model')!='glm-5.3-flash' or cfg.get('role_model')!='glm-5.3-flash':
        raise ValueError('All five roles must use the authorized external glm-5.3-flash model')
    destination.parent.mkdir(parents=True,exist_ok=True)
    stage=destination.with_name('osworld.build-'+uuid.uuid4().hex[:12]);stage.mkdir()
    # A failed build remains identifiable and contains no task execution or charges.
    (stage/'BUILDING.json').write_text(json.dumps({'destination':str(destination),'model_calls':0}))
    for name in ['logs','runs','assets','tasks']:(stage/name).mkdir()
    origins={}
    for name in RUNTIME_FILES:
        origins[name]={'path':str(runtime/name),'sha256':sha(runtime/name)}
        shutil.copyfile(runtime/name,stage/name)
    environment=environment.replace("'experiment':'opencua-baseline-516-20261026'",
        "'experiment':'suz-semantic-3bench-20261027'")
    write_python(stage/'environment.py',environment)
    worker=(stage/'worker.py').read_text()
    worker=worker.replace("choices=['opencua_baseline','suz']","choices=['suz']")
    if 'initial_cache=prepare_cache(' in worker:
        raise RuntimeError('Repaired worker must create one fresh VM per attempt; obsolete double-reset worker detected')
    write_python(stage/'worker.py',worker)
    guard=(stage/'runtime_guard.py').read_text().replace("'opencua-r2-'","'suz-sem50-os-'")
    write_python(stage/'runtime_guard.py',guard)
    write_python(stage/'common.py',COMMON)
    shutil.copyfile(root/'preflight_os.py',stage/'preflight_os.py')
    shutil.copyfile(root/'model-config.json',stage/'model-config.json')
    for name in ['.venv','OSWorld','vm']:(stage/name).symlink_to((runtime/name).resolve(),target_is_directory=True)
    (stage/'SUZ').symlink_to(root/'SUZ',target_is_directory=True)
    (stage/'secrets').symlink_to(root/'secrets',target_is_directory=True)
    frozen=[]
    for index,row in enumerate(rows):
        original=(cohort/checked_relative(row['path'])).resolve()
        if not original.is_relative_to(cohort.resolve()):raise ValueError('Task path escapes frozen cohort')
        data=original.read_bytes();digest=hashlib.sha256(data).hexdigest()
        if digest!=row['sha256']:raise RuntimeError('Frozen task hash mismatch: '+row['id'])
        task=json.loads(data)
        if task['id']!=row['id']:raise ValueError('Frozen task identity mismatch')
        target=stage/'tasks'/(row['id']+'.json');target.write_bytes(data)
        frozen.append({**row,'index':index,'path':str(Path('tasks')/target.name),'sha256':digest})
    (stage/'task-manifest.json').write_text(json.dumps({**manifest,'tasks':frozen},indent=2),encoding='utf-8')
    copied_assets=copy_cached_assets(runtime,stage,[r['id'] for r in rows])
    provenance={'runtime_root':str(runtime),'runtime_sources':origins,'cpu_only':True,'model_calls':0,
        'source_lock_sha256':sha(root/'source-lock.json'),'cohort_manifest_sha256':sha(cohort/'manifest.json'),
        'task_count':len(rows),'copied_public_fixtures':copied_assets,'model_config_sha256':sha(root/'model-config.json'),
        'shared_cold_start_guard_preserved':True,'budget_total_cny':1200,'task_budget_cny':8}
    (stage/'build-provenance.json').write_text(json.dumps(provenance,indent=2),encoding='utf-8')
    (stage/'BUILDING.json').unlink()
    os.rename(stage,destination)
    return {'environment_root':str(destination),'python':str(destination/'.venv/bin/python'),
        'preflight_command':[str(destination/'.venv/bin/python'),'-u',str(destination/'preflight_os.py')],
        'worker_command':[str(destination/'.venv/bin/python'),'-u',str(destination/'worker.py'),'--index','<0..49>','--mode','suz'],
        'task_output':str(destination/'runs/suz/<task-id>'),'model_calls':0,'task_count':50}


if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('--root',type=Path,default=DEFAULT_ROOT)
    parser.add_argument('--runtime',type=Path,default=DEFAULT_RUNTIME)
    args=parser.parse_args()
    print(json.dumps(build(args.root,args.runtime),indent=2))
