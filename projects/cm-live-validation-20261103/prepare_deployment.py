"""Prepare an isolated, hash-pinned CM deployment; performs no paid calls."""
from pathlib import Path, PurePosixPath
import hashlib
import json
import shutil
import subprocess
import tarfile

ROOT=Path(__file__).resolve().parent
CM=ROOT.parent/'yz-harness-evolution-v06-20261103'
REMOTE=PurePosixPath('/data/share/lizh639/cm-live-validation-20261103')
BASE=PurePosixPath('/data/share/lizh639/gui-seed-selection-20261030/environments/osworld/yz')
TASK_ID='a4d98375-215b-4a4d-aee9-3d4370fccc41'
out=ROOT/'bundle-r2'
out.mkdir(exist_ok=False)
lock=json.loads(subprocess.check_output(['node',str(CM/'cli.mjs'),'lock'],text=True,encoding='utf-8'))
for row in lock['files']:
    dst=out/'runtime'/row['path'];dst.parent.mkdir(parents=True,exist_ok=True)
    shutil.copyfile(CM/row['path'],dst)
for name in ('package.json','README.md','EVALUATION.txt'):
    shutil.copyfile(CM/name,out/'runtime'/name)
for name in ('authorization.json','train.py','run_with_credential.py'):
    shutil.copyfile(ROOT/name,out/name)
shutil.copytree(ROOT/'training-source',out/'training-source')
shutil.copytree(ROOT/'local-suite',out/'local-suite')
def save(path,value):
    path.parent.mkdir(parents=True,exist_ok=True)
    path.write_text(json.dumps(value,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
save(out/'source-lock.json',lock)
for pool in ('transport','controller'):
    d=out/'control'/pool
    save(d/'health.json',{'consecutive_failures':0,'retry_at':0})
    save(d/'settings.json',{'max_inflight':1})
    (d/'slot-0.lock').touch()
original_config=None
overlay_rows=[]
for fixture in (out/'local-suite'/'fixtures').iterdir():
    cfg=json.loads((fixture/'config.json').read_bytes())
    if original_config is None:original_config=dict(cfg)
    for forbidden in ('api_key','token','secret'):
        assert not cfg.get(forbidden), 'literal credential must not enter deployment'
    old=dict(cfg)
    cfg.pop('provider_key_file',None)
    cfg.update(allow_live=True,monetary_limits_disabled=False,api_key_env='SUZ_API_KEY',
        provider_hold_file=str(REMOTE/'provider-hold.json'),
        transport_gate_directory=str(REMOTE/'control/transport'),
        controller_gate_directory=str(REMOTE/'control/controller'),
        shared_budget={'path':str(REMOTE/'budget.sqlite'),'bucket':'evaluation',
                       'total_limit_cny':10,'bucket_limit_cny':8.5},
        max_requests=4,max_seconds=1800,request_timeout=900,first_response_timeout=600,
        stream_idle_timeout=300,transport_recoveries=0)
    save(out/'provenance'/fixture.name/'original-config.json',old)
    shutil.copyfile(fixture/'freeze.json',out/'provenance'/fixture.name/'original-freeze.json')
    save(fixture/'config.json',cfg)
    freeze=json.loads((fixture/'freeze.json').read_bytes())
    freeze['files']['config.json']=hashlib.sha256((fixture/'config.json').read_bytes()).hexdigest()
    save(fixture/'freeze.json',freeze)
    overlay_rows.append({'fixture':fixture.name,'changed_config_keys':[k for k in set(old)|set(cfg) if old.get(k)!=cfg.get(k)],
        'reason':'isolated admission, credentials by environment, shared 10 CNY cap and bounded transport; model messages/images/parameters unchanged',
        'original_payload_sha256':hashlib.sha256((fixture/'payload.json').read_bytes()).hexdigest()})
save(out/'provenance/execution-overlays.json',overlay_rows)
profile=json.loads(next((out/'local-suite/fixtures').glob('*/config.json')).read_bytes())
profile.update(max_requests=100,max_steps=25,max_seconds=1800,
               benchmark='osworld',require_final_answer=False)
save(out/'task-model-config.json',profile)
learning=dict(profile)
learning.update(max_requests=2,budget_cny=1.5)
learning['shared_budget']={**profile['shared_budget'],'bucket':'learning','bucket_limit_cny':1.5}
save(out/'learning-config.json',learning)
suite=json.loads((out/'local-suite/local-cases.json').read_bytes())
for case in suite['local_cases']:case['fixture_dir']='local-suite/'+case['fixture_dir']
suite['task_cases']=[{'case_id':'osworld-auto-lock-heldout','task_id':TASK_ID,'adapter':'osworld',
  'task_file':'environment/task.json','config_file':'task-model-config.json',
  'environment':{'provider_name':'docker','path_to_vm':str(BASE/'vm/Ubuntu.qcow2'),
    'cache_dir':str(REMOTE/'task-cache'),'headless':True,'screen_size':[1920,1080],
    'recording_update':'off'},'interaction_authorized':True}]
save(out/'suite.json',suite)
save(out/'background.json',{'schema_version':1,'registry':str(REMOTE/'registry'),
  'workspace':str(REMOTE/'background-work'),'python':str(BASE/'.venv/bin/python'),
  'node':str(BASE/'.venv/bin/node'),'suite':str(REMOTE/'suite.json'),
  'budget_cny':8.5,'per_case_budget_cny':3,'max_jobs':1,'poll_seconds':5,
  'case_timeout_seconds':1800,'cost_ratio_limit':1.05,'allow_live':True})
manifest={str(p.relative_to(out)).replace('\\','/'):hashlib.sha256(p.read_bytes()).hexdigest()
          for p in out.rglob('*') if p.is_file()}
save(out/'deployment-manifest.json',{'runtime_sha256':lock['sha256'],'files':manifest,
     'task_environment_pending_preflight':True})
archive=ROOT/'cm-deployment-r2.tar.gz'
with tarfile.open(archive,'w:gz') as tar:
    for p in out.iterdir():tar.add(p,arcname=p.name)
print(json.dumps({'files':len(manifest),'archive_bytes':archive.stat().st_size,'runtime_sha256':lock['sha256']}))
