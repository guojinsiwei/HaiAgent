"""Stage or start one independent fixed-policy evaluation. No lineage advancement."""
from pathlib import Path
import fcntl, hashlib, importlib.util, json, os, shutil, subprocess, sys, tempfile
from datetime import datetime, timezone
HERE=Path(__file__).resolve().parent
BASE=HERE.parent
PROJECT=HERE/'delta2_harness_v8p'
OLD=BASE/'delta2-harness-v8-20261214'
PREVIOUS=BASE/'tb2-delta2-harness-v8-dev1-20261214'
SUPPLEMENT=BASE/(PREVIOUS.name+'-connect1')
DEST=BASE/'tb2-delta2-v8p-expanded-20261214'
NODE=OLD/'node'
CACHE=HERE/'official'
REG=HERE/'registration'
assert __debug__ and HERE==Path('/mnt/data3/surf3/delta2-harness-v8p-20261214')
def load(name,p):
    spec=importlib.util.spec_from_file_location(name,p)
    module=importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module
def sha(path):
    with path.open('rb') as f:return hashlib.file_digest(f,'sha256').hexdigest()
def read(p):return json.loads(p.read_bytes())
def write(p,v):
    with p.open('x') as f:json.dump(v,f,indent=2);f.write('\n')
def digest(v):return hashlib.sha256(json.dumps(v,separators=(',',':'),ensure_ascii=False).encode()).hexdigest()
def stamp():return datetime.now(timezone.utc).isoformat()
def pinned():
    for name,h in read(HERE/'manifest.json').items():
        assert sha(HERE/name)==h,name
    assert sha(NODE)=='e237a2839d0cbdc9a9a2adda1a184afc0f5b20306ffbe923af5686550472d8a8'
    assert sha(SUPPLEMENT/'model_proxy.py')=='eec82cb7e7eb554994e4deac3c74f7c2f308b15fda1732b48351f83430c9a5a5'
    assert not (HERE/'STOP').exists() and not (DEST/'launch-once.marker').exists()
pinned()
stage=load('v8_stage',PROJECT/'scripts/stage-v8.py')
usage=load('usage_patch',HERE/'usage_patch.py')
host=stage.host_module()
source=host.source_hashes(host.source_modules(PROJECT))[1]
assert source=='5c4c710de0ef39048fed35f9c4af42666e10ccac488254be99c501405fa320e0'
assert sha(HERE/'selection.json')=='29f254ee32d946422757395fd38d497de092d58b3d729a334d9e32213e86879a'
selection=read(HERE/'selection.json')
tasks=selection['tasks']
old=read(PREVIOUS/'paired-study.json')
sid=old.pop('studyId')
assert sid==digest(old)=='37ab489f46a607c7442ab2a09d99630e2621a4b9b792b9f9ff84bca8b29a2b86'
assert old['parentId']=='3a655c393ae5724a4efaa79751d2b81e75671a2fe8842883308b97b57dfac9e4'
assert old['candidateId']=='d71a86009b6d0b3cc4dc8f587e7c6642327a457eb8f8811c32f8f6e56efc37b8'
assert len(tasks)==len(set(tasks))==20
assert set(tasks).isdisjoint(old['tasks']+old['heldout']+read(OLD/'lineage/round-001/record.json')['diagnostic'])
assert set(tasks)==set(selection['sources'])
assert all(Path(d).name==d and d.startswith('tb2-') for d in selection['sources'].values())

def cache():
    src=BASE/'monitor12-inputs-20261213-yai1ijw8/prepare.py'
    assert sha(src)=='3d5021fdd38272fe5c94959cb44d9939d3568929389486b30e071fd4ae2f5e14'
    builder=load('tb_builder',src)
    builder.TASKS={t:selection['sources'][t] for t in tasks}
    if not CACHE.exists():
        tmp=Path(tempfile.mkdtemp(dir=HERE,prefix='official-'))
        builder.prepare_cache(tmp)
        tmp.rename(CACHE)
    for t in tasks:
        d=CACHE/'dependency-cache'/t
        assert sha(d/'dependencies.tar')==read(d/'ready.json')['archive_sha256'],t
    print('Verified all',len(tasks),'official task packages, image locks and verifier archives')
def register():
    if not REG.exists():
        tmp=Path(tempfile.mkdtemp(dir=HERE,prefix='registration-'))
        for k,policy in old['policies'].items():
            assert read(OLD/'lineage/round-001'/(k+'.json'))==policy
            write(tmp/(k+'.json'),policy)
        body=dict(old,purpose='evaluation',createdAt=stamp(),tasks=tasks,sourceHash=source,
                  frozenFrom=sid,selectionHash=sha(HERE/'selection.json'),updatePolicy=False)
        write(tmp/'paired-study.json',dict(body,studyId=digest(body)))
        tmp.rename(REG)
    reg=read(REG/'paired-study.json')
    assert reg['sourceHash']==source and reg['policies']==old['policies'] and reg['tasks']==tasks
    assert reg['selectionHash']==sha(HERE/'selection.json')
    stage.plan(REG,stage.MODE,source,node=NODE)
    return reg
def verify():
    reg=register()
    p=read(DEST/'protocol.json')
    ref=read(PREVIOUS/'protocol.json')
    for key in ('model','temperature','thinking','reasoning_effort','endpoint','model_request_concurrency',
                'benchmark','commit','cross_task_memory','approved_ingress','shared_provider_guard_sha256'):
        assert p[key]==ref[key],key
    assert p['experiment']['concurrency']==8 and p['model_request_concurrency']==4
    assert not p['monitorEnabled'] and p['selection']==tasks and p['treatment']==reg['policies']
    assert p['timing']['validation']==reg['studyId'] and reg==read(DEST/'paired-study.json')
    assert p['experiment']['paid_attempts_per_arm_task']==1
    usage.verify(DEST)
    for f in ('dispatch.py','model_proxy.py','spending.py','tb_capacity_policy.py','timing_ingress.py','budget-overlay/hld-new/relay-gpt-responses.mjs'):
        assert sha(DEST/f)==sha(SUPPLEMENT/f),f
    oldb,b=[read(d/'budget-profile.json') for d in (PREVIOUS,DEST)]
    for k in set(oldb)-{'jobs','campaign_limit_microcny'}:assert oldb[k]==b[k],k
    assert b['campaign_limit_microcny']==len(tasks)*2*50_000_000 and len(set(b['jobs']))==2*len(tasks)
    probe="""import json,os,campaign
from pathlib import Path
from timing_binding import trial_pin
from supplement_capacity import supplement_request_cap
campaign.validate()
root=Path.cwd()
plan=json.loads((root/'timing-plan.json').read_bytes())
rows=json.loads((root/'claimed-pending.json').read_bytes())['rows']
assert supplement_request_cap()==4 and len(rows)==40
assert {(r['task'],r['arm']) for r in rows}=={(t,a) for t in plan['tasks'] for a in plan['policies']}
for r in rows:
    assert r['state']=='pending'
    os.environ.update(TIMING_JOB=r['job'],PAIRED_TASK=r['task'])
    pin=trial_pin()
    assert pin['task']==r['task'] and pin['trialArm']==r['arm'] and pin['monitorArm']=='monitor-off'
    assert pin['validation']==plan['validation'] and pin['sourceHash']==plan['sourceHash']
    assert pin['policy']==plan['policies'][r['arm']]==json.loads((root/'budget-overlay/hld-new'/pin['file']).read_bytes())
print('Verified native bindings',len(rows),flush=True)
"""
    subprocess.run([DEST/'venv/bin/python','-B','-c',probe],cwd=DEST,check=True,timeout=180)
    return dict(seal=sha(DEST/'ready.json'),source=source,study=reg['studyId'],policies=[reg['parentId'],reg['candidateId']],total=len(b['jobs']))
def prepare():
    assert not DEST.exists()
    cache()
    register()
    original=host.write
    def tagged(path,data):
        if path.name=='protocol.json':
            usage.install(path.parent,data)
            proxy=path.parent/'model_proxy.py'
            assert sha(proxy)==sha(PREVIOUS/'model_proxy.py')
            shutil.copyfile(SUPPLEMENT/'model_proxy.py',proxy)
            data.update(comparison='Fixed v2 vs frozen v8 policy with shared completion guard, Monitor off',
                        purpose='evaluation',historical_exposure=selection['priorOverlap'])
        original(path,data)
    host.write=tagged
    stage.host_module=lambda:host
    stage.stage(REG,DEST,node=NODE,task_cache=CACHE)
    ready=verify()
    write(HERE/'prepared.json',ready)
    print(json.dumps(ready))
def launch():
    assert read(HERE/'prepared.json')==verify()
    pinned()
    subprocess.run([DEST/'venv/bin/python','-B','dispatch.py','launch'],cwd=DEST,check=True,timeout=300)
    receipt=read(DEST/'ingress-verified.json')
    assert (DEST/'launch-once.marker').is_file() and receipt['peer']=='86.53.207.207' and not receipt['fallback']
    assert receipt['origins'] and all(x['country']=='GB' for x in receipt['origins'])
    launched=dict(utc=stamp(),campaign=str(DEST),ingress=receipt,**read(HERE/'prepared.json'))
    write(HERE/'launched.json',launched)
    print(json.dumps(launched))
if __name__=='__main__':
    with (HERE/'expand.lock').open('a') as f:
        fcntl.flock(f,fcntl.LOCK_EX|fcntl.LOCK_NB)
        assert len(sys.argv)==2
        {'prepare':prepare,'launch':launch,'cache':cache}[sys.argv[1]]()
