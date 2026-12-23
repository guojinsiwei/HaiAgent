"""Matched fresh three-arm TB2 trial, with frozen Delta and desktop v2 controls."""
from pathlib import Path
import fcntl,hashlib,importlib.util,json,os,shutil,subprocess,sys
from datetime import datetime,timezone

HERE=Path(__file__).resolve().parent
BASE=HERE.parent
assert __debug__ and HERE==Path('/mnt/data3/surf3/delta-v3-12-20261218')
CTRL=BASE/'delta2-harness-v8p-20261214'
PRIOR=BASE/'tb2-delta2-v2-v8p-12-20261214'
HIST=BASE/'tb2-delta2-monitor12-20261213'
DEST=BASE/'tb2-delta-v3-12-20261218'
PROJECT=HERE/'project'
COMMON=CTRL/'delta2_adaptive/scripts'
REG=HERE/'registration'
os.umask(0o077)
arms=['delta','v2','v3']
dirs={a:(PROJECT if a=='v3' else HERE/a)/'src' for a in arms}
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
sources={}
for a in arms:
    hashes,ordered=host.source_hashes({p.name:p.read_bytes() for p in sorted(dirs[a].glob('*.mjs'))})
    sources[a]=digest(hashes,True) if a=='delta' else ordered
assert sources['delta']=='5e342ae55aae10e97072474955bff3b8477b6f23769db232f3a8515978853bb6'
SRC=sources['v3']
assert host.source_hashes(host.source_modules(PROJECT))[1]==SRC
old=read(HERE/'v2-plan.json')
assert old==read(HIST/'timing-plan.json') and old['sourceHash']=='c063151d04f7f77cf3540e77150a84f83165bec712f0cb02099ae9364bc23ccf'
assert old['policies']['monitor-off']=={'version':2,'stallThreshold':3}
tasks=old['tasks']
assert len(set(tasks))==len(tasks)==12
assert old['sourceHash']==sources['v2']
policy=old['policies']['monitor-off']
reg=dict(sourceHash=SRC,sources=sources,tasks=tasks,policies={'delta':None,'v2':policy,'v3':policy},parentId=None,
         treatment={a:dict(monitor=a=='delta',advisor=a!='v3',integratedDiagnosis=a=='v3',critic=True,plannerProtocol=3) for a in arms},
         historicalRoster=old['validation'],updatePolicy=False,purpose='matched_evaluation')
reg['studyId']=digest(reg)
mode='develop-no-monitor'
def plan(study,kind,source):
    assert kind==mode and source==SRC and read(study/'paired-study.json')==reg
    return dict(mode='matched-delta-v3',tasks=tasks,validation=reg['studyId'],sourceHash=SRC,sources=sources,policies=reg['policies'])
def bind_arms(root,proto):
    # The same native runner installs one sealed source archive per treatment.
    overlay=root/'budget-overlay/hld-new'
    parent=read(root/'algorithm-source-lock.json')
    helper=(PROJECT/'scripts/restore-checkpoint.mjs').read_bytes()
    assert hashlib.sha256(helper).hexdigest()=='dd3a0471d60210ef19e2bb04034ff234c1c289f361f76d7b60547218cc8cc082'
    locks=parent['arms']
    for arm in arms:
        modules={p.name:p.read_bytes() for p in sorted(dirs[arm].glob('*.mjs'))}
        hashes,ordered=host.source_hashes(modules)
        assert (digest(hashes,True) if arm=='delta' else ordered)==sources[arm]
        lock=dict(locks['hld-new'],method=arm+' '+sources[arm][:12],sources=hashes)
        assert all(n in hashes for n in lock['modules'])
        locks[arm]=lock
        host.write_source_archive(root,modules,lock,helper)
        (root/'adaptive-src.tar.gz').rename(root/(arm+'.src.tar.gz'))
    shutil.copyfile(root/'v3.src.tar.gz',root/'adaptive-src.tar.gz')
    locks['hld-new']=locks['v3']
    (root/'algorithm-source-lock.json').write_text(json.dumps({**locks['v3'],'arms':locks},indent=2)+'\n')
    host.replace(root/'host_agent.py',"        await env.upload_file(ROOT/'adaptive-src.tar.gz',",
        """        from timing_binding import trial_pin
        await env.upload_file(ROOT/(trial_pin()['trialArm']+'.src.tar.gz'),""")
    pin=root/'timing_binding.py'
    host.replace(pin,"sourceHash=plan['sourceHash']","sourceHash=plan['sources'][job['arm']]")
    host.replace(pin,"monitorArm='monitor-off'","monitorArm='monitor-on' if job['arm']=='delta' else 'monitor-off'")
    runner=overlay/'container-run.mjs'
    buf=runner.read_text()
    start=buf.index('if (bundle.workflowPin?.validation!==')
    end=buf.index('if (!bundle.workflowPin?.task',start)
    runner.write_text(buf[:start]+f"""if (bundle.workflowPin.validation!=={json.dumps(reg['studyId'])} ||
    bundle.workflowPin.sourceHash!==({json.dumps(sources)})[env.DELTA_TRIAL_ARM])
    throw Error('Mismatched registered source');
env.DELTA_V3_SOURCE_HASH=bundle.workflowPin.sourceHash;
env.HLD_PLANNER_PROTOCOL='3';
"""+buf[end:])
    probe=root/'entry_probe.py'
    host.replace(probe,"['arms'][agent.source_arm]","['arms'][payload['workflowPin']['trialArm']]")
    data=probe.read_text()
    i=data.index("    events=await agent.exec_as_root(environment,\"grep -h -F 'delta_review_policy_loaded'")
    j=data.index('    assert ledger.status()',i)
    probe.write_text(data[:i]+"""    assert receipt['sourceHash']==pin['sourceHash'] and receipt['advisorEnabled']==(pin['trialArm']!='v3')
    assert receipt['plannerProtocol']==3
    if pin['policy'] is not None:
"""+''.join(' '+line for line in data[i:j].splitlines(True))+data[j:])
    # Run the free preflights in parallel. Before releasing further paid jobs,
    # observe a successful provider settlement on the first matched trio.
    campaign=root/'campaign.py'
    host.replace(campaign,'    return choose(rows, active_arms, external_rows())',"""    options=choose(rows,active_arms,external_rows())
    if not getattr(boost_candidates,'provider_ready',False):
        paid=[r for r in rows if r.get('preflight_ok') and r['state']!='pending']
        for r in paid:
            for p in (ROOT/'jobs'/r['job']).glob('*/agent/live/provider-events.jsonl'):
                if 'settlement_accepted' in p.read_text(errors='replace'):
                    boost_candidates.provider_ready=True
                    return options
        if not paid and not any(r.get('preflight_ok') for r in options):
            return options
        available=max(0,3-len(paid))
        safe=[]
        for r in options:
            if r.get('preflight_ok'):
                if not available:continue
                available-=1
            safe.append(r)
        return safe
    return options""")
    proto.update(purpose='evaluation',comparison='Fresh Delta, fixed Monitor-off v2, and integrated Planner v3',
        source_by_arm={a:locks[a]['method'] for a in arms},
        source_trees={a:digest(locks[a]['sources'],True) for a in arms},
        monitorEnabled={a:a=='delta' for a in arms},advisorEnabled={a:a!='v3' for a in arms},
        treatment=reg['treatment'],historical_exposure='All 12 original tasks from '+old['validation'])

def prepare():
    assert not DEST.exists()
    REG.mkdir(exist_ok=True)
    if not (REG/'paired-study.json').exists():save(REG/'paired-study.json',reg)
    for name in ('overlap_capacity.py','timing_ingress.py'):
        shutil.copyfile(COMMON/name,PROJECT/'scripts'/name)
    orig_patch=host.patch_host
    def patch(root,arms):
        assert arms==['delta','v2','v3']
        orig_patch(root,arms)
        stage.bind_host(host,root,{**reg,'candidateId':None})
        host.replace(root/'queue_policy.py','ARMS[i%2:]+ARMS[:i%2]','ARMS[i%3:]+ARMS[:i%3]')
        host.replace(root/'queue_policy.py','len(names)!=20 or len(set(names))!=20','len(names)!=12 or len(set(names))!=12')
        host.replace(root/'queue_policy.py','Expected 20 unique frozen tasks','Expected 12 unique frozen tasks')
    original=host.write
    def write(path,obj):
        if path.name=='protocol.json':
            usage.install(path.parent,obj)
            proxy=path.parent/'model_proxy.py'
            assert sha(proxy)==sha(BASE/'tb2-delta2-harness-v8-dev1-20261214/model_proxy.py')
            shutil.copyfile(PRIOR/'model_proxy.py',proxy)
            bind_arms(path.parent,obj)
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
    assert p['selection']==tasks and p['monitorEnabled']=={'delta':True,'v2':False,'v3':False} and p['arms']==arms
    assert p['experiment']['concurrency']==8 and p['experiment']['paid_attempts_per_arm_task']==1
    assert p['approved_ingress']['pinned_ipv4']==stage.PEER=='86.53.207.207'
    usage.verify(DEST)
    for f in ('dispatch.py','model_proxy.py','spending.py','tb_capacity_policy.py','timing_ingress.py','budget-overlay/hld-new/relay-gpt-responses.mjs'):
        assert sha(DEST/f)==sha(PRIOR/f),f
    b=read(DEST/'budget-profile.json')
    for ref in [read(d/'budget-profile.json') for d in (HIST,PRIOR)]:
        for k in ('solver_seconds','requests_per_task','tools_per_task','task_limit_microcny','input_ceiling_tokens','max_output_tokens'):
            assert b[k]==ref[k],k
    assert b['campaign_limit_microcny']==1800000000 and len(set(b['jobs']))==36
    probe="""import json,os,campaign,queue_policy
from pathlib import Path
from timing_binding import trial_pin
from supplement_capacity import supplement_request_cap
campaign.validate()
root=Path.cwd()
plan=json.loads((root/'timing-plan.json').read_bytes())
rows=json.loads((root/'claimed-pending.json').read_bytes())['rows']
assert supplement_request_cap()==4 and len(rows)==36 and len(queue_policy.candidates(rows,[]))==8
arms=['delta','v2','v3']
assert [(r['task'],r['arm']) for r in rows]==[(t,a) for i,t in enumerate(plan['tasks']) for a in arms[i%3:]+arms[:i%3]]
for r in rows:
    assert r['state']=='pending'
    os.environ.update(TIMING_JOB=r['job'],PAIRED_TASK=r['task'])
    pin=trial_pin()
    assert pin['task']==r['task'] and pin['trialArm']==r['arm'] and pin['monitorArm']==('monitor-on' if r['arm']=='delta' else 'monitor-off')
    assert pin['validation']==plan['validation'] and pin['sourceHash']==plan['sources'][r['arm']]
    assert pin['policy']==plan['policies'][r['arm']]
    if pin['policy'] is not None:
        assert pin['policy']==json.loads((root/'budget-overlay/hld-new'/pin['file']).read_bytes())
    else:assert r['arm']=='delta' and pin['file'] is None
print('Verified 36 frozen task and policy bindings',flush=True)
"""
    subprocess.run([DEST/'venv/bin/python','-B','-c',probe],cwd=DEST,check=True,timeout=180)
    return dict(sources=sources,policies=reg['policies'],study=reg['studyId'],tasks=tasks,seal=sha(DEST/'ready.json'))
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
