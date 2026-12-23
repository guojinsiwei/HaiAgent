"""Single fresh arm against the historical monitor-off cohort. Never rerun an old job."""
from pathlib import Path
import fcntl,hashlib,importlib.util,json,os,shutil,subprocess,sys
from datetime import datetime,timezone

HERE=Path(__file__).resolve().parent
BASE=HERE.parent
assert __debug__ and HERE==Path('/mnt/data3/surf3/delta2-v2-v8p-12-20261214')
CTRL=BASE/'delta2-harness-v8p-20261214'
PRIOR=BASE/'tb2-delta2-v8p-expanded-20261214'
HIST=BASE/'tb2-delta2-monitor12-20261213'
DEST=BASE/'tb2-delta2-v2-v8p-12-20261214'
PROJECT=HERE/'project'
COMMON=CTRL/'delta2_adaptive/scripts'
REG=HERE/'registration'
SRC='f714491027dacfda64ca3234f181e3f7d385b217696413ed826c8b2ddad12393'
PIN='3a655c393ae5724a4efaa79751d2b81e75671a2fe8842883308b97b57dfac9e4'
def read(f):return json.loads(f.read_bytes())
def sha(f):
    with f.open('rb') as s:return hashlib.file_digest(s,'sha256').hexdigest()
def digest(v,sort=False):
    return hashlib.sha256(json.dumps(v,sort_keys=sort,separators=(',',':')).encode()).hexdigest()
def save(f,v):
    with f.open('x') as s:json.dump(v,s,indent=2);s.write('\n')
def load(name,p):
    spec=importlib.util.spec_from_file_location(name,p)
    m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m)
    return m
for root,manifest in [(HERE,'manifest.json'),(CTRL,'parent-manifest.json')]:
    for k,h in read(HERE/manifest).items():assert sha(root/k)==h,k
assert sha(PRIOR/'model_proxy.py')=='eec82cb7e7eb554994e4deac3c74f7c2f308b15fda1732b48351f83430c9a5a5'
assert not (HERE/'STOP').exists() and not (DEST/'launch-once.marker').exists()
stage=load('stage',CTRL/'delta2_harness_v8p/scripts/stage-v8.py')
usage=load('usage',CTRL/'usage_patch.py')
host=stage.host_module()
sys.path.insert(0,str(COMMON))
stage.check_template(read(host.TEMPLATE/'protocol.json'))
assert host.source_hashes(host.source_modules(PROJECT))[1]==SRC
old=read(HERE/'v2-plan.json')
assert old==read(HIST/'timing-plan.json') and old['sourceHash']=='c063151d04f7f77cf3540e77150a84f83165bec712f0cb02099ae9364bc23ccf'
assert old['policies']['monitor-off']=={'version':2,'stallThreshold':3}
tasks=old['tasks']
assert len(set(tasks))==len(tasks)==12
policy=read(PROJECT/'profiles/incumbent.json')
assert digest(policy,True)==PIN and policy==read(PRIOR/'timing-plan.json')['policies']['incumbent']
origin=[r for r in read(HIST/'admissions.json')['rows'] if r['arm']=='monitor-off']
assert sorted([r['task'] for r in origin])==sorted(tasks)
assert all(r['state']=='done' and r['engineering_clean'] and r['result']['reward'] in [0,1] for r in origin)
reg=dict(sourceHash=SRC,tasks=tasks,policies={'incumbent':policy},parentId=PIN,
         historicalControl=old['validation'],historicalArm='monitor-off',updatePolicy=False,purpose='evaluation')
reg['studyId']=digest(reg)
mode='develop-no-monitor'
def plan(study,kind,source):
    assert kind==mode and source==SRC and read(study/'paired-study.json')==reg
    return dict(mode=kind,tasks=tasks,validation=reg['studyId'],sourceHash=SRC,policies=reg['policies'])
def prepare():
    assert not DEST.exists()
    REG.mkdir(exist_ok=True)
    if not (REG/'paired-study.json').exists():save(REG/'paired-study.json',reg)
    for name in ('overlap_capacity.py','timing_ingress.py'):
        shutil.copyfile(COMMON/name,PROJECT/'scripts'/name)
    orig_patch=host.patch_host
    def patch(root,arms):
        assert arms==['incumbent']
        orig_patch(root,arms)
        stage.bind_host(host,root,{**reg,'candidateId':None})
        # The old 4 slots per arm shared 8 workers. One arm now uses all 8.
        # Provider backpressure remains 4, including planner and verifier calls.
        host.replace(root/'queue_policy.py',"busy[r['arm']]<4","busy[r['arm']]<8")
        host.replace(root/'queue_policy.py','len(names)!=20 or len(set(names))!=20','len(names)!=12 or len(set(names))!=12')
        host.replace(root/'queue_policy.py','Expected 20 unique frozen tasks','Expected 12 unique frozen tasks')
    original=host.write
    def write(path,obj):
        if path.name=='protocol.json':
            usage.install(path.parent,obj)
            proxy=path.parent/'model_proxy.py'
            assert sha(proxy)==sha(BASE/'tb2-delta2-harness-v8-dev1-20261214/model_proxy.py')
            shutil.copyfile(PRIOR/'model_proxy.py',proxy)
            obj.update(purpose='evaluation',comparison='v2 timing on v8p, fixed policy vs historical v2 monitor-off',
                       historical_exposure='All 12 original tasks from '+old['validation'])
        original(path,obj)
    host.plan=plan
    host.patch_host=patch
    host.write=write
    host.stage(host.TEMPLATE,PROJECT,REG,mode,DEST,task_cache=HIST)
def verify():
    assert read(DEST/'paired-study.json')==reg and read(DEST/'timing-plan.json')==plan(REG,mode,SRC)
    p=read(DEST/'protocol.json')
    for ref in [read(HIST/'protocol.json'),read(PRIOR/'protocol.json')]:
        for k in ['model','temperature','thinking','reasoning_effort','endpoint','benchmark','commit',
                  'model_request_concurrency','cross_task_memory','approved_ingress']:
            assert p[k]==ref[k],k
    assert p['selection']==tasks and p['monitorEnabled']==False and p['arms']==['incumbent']
    assert p['experiment']['concurrency']==8 and p['experiment']['paid_attempts_per_arm_task']==1
    assert p['approved_ingress']['pinned_ipv4']==stage.PEER=='86.53.207.207'
    usage.verify(DEST)
    for f in ('dispatch.py','model_proxy.py','spending.py','tb_capacity_policy.py','timing_ingress.py','budget-overlay/hld-new/relay-gpt-responses.mjs'):
        assert sha(DEST/f)==sha(PRIOR/f),f
    b=read(DEST/'budget-profile.json')
    for ref in [read(d/'budget-profile.json') for d in (HIST,PRIOR)]:
        for k in ('solver_seconds','requests_per_task','tools_per_task','task_limit_microcny','input_ceiling_tokens','max_output_tokens'):
            assert b[k]==ref[k],k
    assert b['campaign_limit_microcny']==600000000 and len(set(b['jobs']))==12
    probe="""import json,os,campaign,queue_policy
from pathlib import Path
from timing_binding import trial_pin
from supplement_capacity import supplement_request_cap
campaign.validate()
root=Path.cwd()
plan=json.loads((root/'timing-plan.json').read_bytes())
rows=json.loads((root/'claimed-pending.json').read_bytes())['rows']
assert supplement_request_cap()==4 and len(rows)==12 and len(queue_policy.candidates(rows,[]))==8
assert [(r['task'],r['arm']) for r in rows]==[(t,'incumbent') for t in plan['tasks']]
for r in rows:
    assert r['state']=='pending'
    os.environ.update(TIMING_JOB=r['job'],PAIRED_TASK=r['task'])
    pin=trial_pin()
    assert pin['task']==r['task'] and pin['trialArm']=='incumbent' and pin['monitorArm']=='monitor-off'
    assert pin['validation']==plan['validation'] and pin['sourceHash']==plan['sourceHash']
    assert pin['policy']==plan['policies']['incumbent']==json.loads((root/'budget-overlay/hld-new'/pin['file']).read_bytes())
print('Verified 12 frozen task and policy bindings',flush=True)
"""
    subprocess.run([DEST/'venv/bin/python','-B','-c',probe],cwd=DEST,check=True,timeout=180)
    return dict(source=SRC,policy=PIN,study=reg['studyId'],tasks=tasks,seal=sha(DEST/'ready.json'))
def main():
    action=sys.argv[1]
    if action=='prepare':
        if not DEST.exists():prepare()
        receipt=verify()
        if not (HERE/'prepared.json').exists():save(HERE/'prepared.json',receipt)
        assert receipt==read(HERE/'prepared.json')
        print(json.dumps(receipt))
    elif action=='launch':
        assert read(HERE/'prepared.json')==verify()
        assert not (HERE/'STOP').exists() and not (DEST/'launch-once.marker').exists()
        subprocess.run([DEST/'venv/bin/python','-B','dispatch.py','launch'],cwd=DEST,check=True,timeout=300)
        ingress=read(DEST/'ingress-verified.json')
        assert (DEST/'launch-once.marker').is_file() and ingress['peer']==stage.PEER and not ingress['fallback']
        assert ingress['origins'] and all(x['country']=='GB' for x in ingress['origins'])
        receipt=dict(utc=datetime.now(timezone.utc).isoformat(),ingress=ingress,campaign=str(DEST),**read(HERE/'prepared.json'))
        save(HERE/'launched.json',receipt)
        print(json.dumps(receipt))
    else: raise ValueError('Expected prepare or launch')
with (HERE/'deploy.lock').open('a') as f:
    fcntl.flock(f,fcntl.LOCK_EX|fcntl.LOCK_NB)
    main()
