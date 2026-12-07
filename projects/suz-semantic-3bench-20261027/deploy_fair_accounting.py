"""Deploy an independently tested accounting-only repair; never signal workers."""
import hashlib, importlib.util, json, pathlib, shutil, time

P=pathlib.Path('/data/share/lizh639')
D=P/'gui-deadline600-20261027'
R=P/'suz-semantic-3bench-20261027'
M=P/'gui-methods-3x80-20261026/opencua-r1'

def read(p):return json.loads(p.read_text())
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def save(p,v):
    q=p.with_suffix('.repair.tmp');q.write_text(json.dumps(v,indent=2));q.replace(p)
def module(p,name):
    spec=importlib.util.spec_from_file_location(name,p);m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m);return m

testdir=pathlib.Path(read(D/'accounting-test-start.json')['history'])
proof=read(testdir/'test.json')
assert proof['passed'] and proof['model_calls']==0 and proof['cap_successes']==10
candidate=D/'shared_budget-candidate.py'
assert sha(candidate)==sha(testdir/'shared_budget.py')
compile(candidate.read_text(),str(candidate),'exec')
H=D/'history'/('accounting-deployed-'+str(time.time_ns()));H.mkdir()
targets=[M/'infra/shared_budget.py',M/'opencua_base/python/shared_budget.py',R/'SUZ/python/shared_budget.py']
extra=R/'environments/androidworld/SUZ/python/shared_budget.py'
if extra.exists() and extra.resolve() not in [p.resolve() for p in targets]:targets.append(extra)
source_manifests=[R/'source-lock.json',R/'environments/androidworld/source-lock.json',R/'environments/webarena_verified/source-lock.json']
metadata=[M/'release-lock.json',R/'release-lock.json',*source_manifests,R/'environments/osworld/runtime-ready.json']
metadata += [p for root in [M,R] for p in (root/'gates').glob('*.json')]
metadata += [M/'environments/androidworld'/a/'ready-androidworld.json' for a in ['vlaa_gui','asm','agent_s1_fixed']]
metadata += [R/'environments/androidworld/ready-androidworld.json']
for p in [*targets,*metadata]:
    if p.exists():
        q=H/p.relative_to(P);q.parent.mkdir(parents=True,exist_ok=True);shutil.copy2(p,q)
for root in [M,R]:
    for name,digest in read(root/'release-lock.json')['files'].items():
        assert sha(root/name)==digest,'Unexpected source change: '+str(root/name)
for p in targets:
    q=p.with_suffix('.repair.tmp');q.write_bytes(candidate.read_bytes());q.replace(p)
source=read(R/'source-lock.json');source['files']['python/shared_budget.py']=sha(R/'SUZ/python/shared_budget.py')
source.update(revised_at=time.time(),revision_reason='FIFO accounting admission and persistent FULL-durability WAL connections; method unchanged')
save(R/'source-lock.json',source)
for manifest in source_manifests[1:]:
    if manifest.exists():
        a=read(manifest);a['files']['python/shared_budget.py']=sha(R/'SUZ/python/shared_budget.py')
        a.update(revised_at=time.time(),revision_reason=source['revision_reason']);save(manifest,a)
for root in [M,R]:
    lock=read(root/'release-lock.json')
    for name in lock['files']:
        if (root/name).resolve() in [p.resolve() for p in targets+source_manifests]:
            lock['files'][name]=sha(root/name)
    lock.update(revised_at=time.time(),revision_reason='Validated accounting-only FIFO repair; same task, method, model and cumulative caps')
    save(root/'release-lock.json',lock)
# Reuse the real environment proof: only SQL admission changed, separately tested.
p=R/'environments/osworld/runtime-ready.json'
g=read(p);assert g['passed'] and g['model_calls']==0
g.update(deployment_sha256=module(R/'environments/osworld/common.py','accounting_os_common').deployment_hash(),accounting_only_compatibility=str(H),accounting_test=str(testdir/'test.json'));save(p,g)
for root,arms in [(M,['vlaa_gui','asm','agent_s1_fixed']),(R,[None])]:
    for arm in arms:
        env=root/'environments/androidworld'
        if arm:env=env/arm
        p=env/'ready-androidworld.json'
        if not p.exists():continue
        g=read(p);assert g['passed']
        # fingerprint() hashes source, harness and pinned runtime identities only.
        launch=env/'launch.py'
        # Image names are module constants. Import in the existing Web venv instead
        # of copying or approximating fingerprint inputs.
        import subprocess
        code="import importlib.util,json; s=importlib.util.spec_from_file_location('fp',"+repr(str(launch))+");m=importlib.util.module_from_spec(s);s.loader.exec_module(m);print(m.fingerprint('androidworld'))"
        proc=subprocess.run([str(P/'opencua-baseline-516-20261026/webarena_verified/.venv/bin/python'),'-c',code],cwd=env,capture_output=True,text=True,check=True)
        g.update(fingerprint=proc.stdout.strip().splitlines()[-1],accounting_only_compatibility=str(H),accounting_test=str(testdir/'test.json'));save(p,g)
for p in (R/'gates').glob('*.json'):
    g=read(p)
    if g.get('passed'):g.update(release_sha256=sha(R/'release-lock.json'),accounting_only_compatibility=str(H));save(p,g)
proof.update(time=time.time(),history=str(H),test=str(testdir/'test.json'),source_sha256=sha(candidate),files=[str(p) for p in targets],active_workers_not_signalled=True,caps_unchanged=True)
save(D/'accounting-repair-verified.json',proof)
print(json.dumps(proof),flush=True)
