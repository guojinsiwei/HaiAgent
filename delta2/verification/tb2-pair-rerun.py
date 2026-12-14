"""Rerun the affected pairs from clean Harbor trials, without a solver deadline."""
from pathlib import Path
import json
import runpy
import shutil
import subprocess
import sys
import tarfile
import tempfile

ROOT = Path.cwd()
RERUN = ROOT.with_name(ROOT.name+'-no-wall')
TASKS = {'circuit-fibsqrt','make-mips-interpreter','path-tracing-reverse'}
FILES = ('provider-guard.mjs','deadline.mjs','messages-protocol.mjs','spending-client.mjs','relay-recovery.mjs')
LOCAL = Path(__file__).resolve().parent
PY = ROOT/'venv/bin/python'


def read(path):
    return json.loads(path.read_bytes())


def write(path, data):
    path.write_text(json.dumps(data,indent=2)+'\n')


def main():
    if RERUN.exists() or (ROOT/'rerun.json').exists():
        raise RuntimeError('Rerun already staged')
    staging = runpy.run_path(str(ROOT/'tb2-pair-expand.py'))
    repair = runpy.run_path(str(LOCAL/'tb2-pair-transport-repair.py'))
    selected = [r for r in read(ROOT/'claimed-pending.json')['rows'] if r['task'] in TASKS]
    assert len(selected)==6
    stages = read(ROOT/'health.json')['rows']
    assert sum(r['state']=='engineering_failure' and r['task'] in TASKS for r in stages)>=5
    stage = Path(tempfile.mkdtemp(prefix='.delta2-no-wall-',dir=ROOT.parent))
    staging['prepare'](stage,selected)
    staging['seal_shard'](stage,selected)
    sha,patch = staging['sha'],staging['patch']
    with tempfile.TemporaryDirectory(prefix='delta2-retry-test-',dir=ROOT.parent) as scratch:
        directory = Path(scratch)
        with tarfile.open(ROOT/'hld-new.tar.gz','r:gz') as tar:
            for member in FILES:
                (directory/member).write_bytes(tar.extractfile('kz/'+member).read())
            node = directory/'node'
            with node.open('wb') as output:
                shutil.copyfileobj(tar.extractfile('node/bin/node'),output)
            node.chmod(0o700)
        overlay_guard = stage/'budget-overlay/hld-new/provider-guard.mjs'
        if overlay_guard.is_file():
            shutil.copy2(overlay_guard,directory/'provider-guard.mjs')
        before = (directory/'provider-guard.mjs').read_text()
        assert sha(directory/'provider-guard.mjs')==read(ROOT/'protocol.json')['shared_provider_guard_sha256']
        after = repair['repair_guard'](before)
        deadline = repair['repair_deadline']((directory/'deadline.mjs').read_text())
        repair['repair_overlay'](stage,after,deadline)
        (directory/'provider-guard.mjs').write_text(after)
        (directory/'deadline.mjs').write_text(deadline)
        shutil.copy2(LOCAL/'tb2-pair-retry-smoke.mjs',directory/'check.mjs')
        proc = subprocess.run([node,directory/'check.mjs'],cwd=directory,check=True,timeout=40,text=True,capture_output=True)
        print(proc.stdout.strip(),flush=True)
        cap_test=directory/'tb2-pair-capped-tool-smoke.mjs'
        shutil.copy2(LOCAL/cap_test.name,cap_test)
        subprocess.run([node,cap_test],cwd=directory,check=True,timeout=45)
        write(stage/'transport-verification.json',dict(passed=True,output=proc.stdout.strip(),
              previous_guard=read(ROOT/'protocol.json')['shared_provider_guard_sha256'],
              guard=sha(directory/'provider-guard.mjs'),deadline=sha(directory/'deadline.mjs')))
    patch(stage/'campaign.py','PORT=33958','PORT=33959')
    patch(stage/'campaign.py','port=56460','port=56461')
    # An old paid attempt can keep solving. Nothing in this queue overlaps it.
    with (stage/'tb_capacity_policy.py').open('a') as handle:
        handle.write(f"""

original_choose=choose
def choose(rows,active_arms,external):
    from recovery import owned_alive
    path=Path({str(ROOT/'health.json')!r})
    status=json.loads(path.read_bytes())
    occupied={{row['task'] for row in status['rows'] if row['state'] in ('running','paid_admitted','preflighting','preflight_admitted')}} if owned_alive(status.get('supervisor_identity')) else set()
    return original_choose([row for row in rows if row['task'] not in occupied],active_arms,external)
""")
    budget=read(stage/'budget-profile.json')
    budget['solver_seconds']=None
    write(stage/'budget-profile.json',budget)
    experiment=read(stage/'experiment.json')
    experiment['solver_seconds']=None
    experiment['concurrency']=6
    write(stage/'experiment.json',experiment)
    protocol=read(stage/'protocol.json')
    protocol['experiment']=experiment
    protocol['budget']['server_solver_seconds']=None
    protocol['shared_provider_guard_sha256']=sha(stage/'budget-overlay/hld-new/provider-guard.mjs')
    protocol['comparison']='Fresh paired reruns with no solver wall-clock cap, original request, tool, money and verifier limits.'
    protocol['concurrency']={'total_across_shards':12,'rerun_max_workers':6,'rerun_model_requests':2}
    write(stage/'protocol.json',protocol)
    (stage/'experiment.py').write_text(f"""import json
def validate_protocol(root):
    read=lambda n:json.loads((root/n).read_bytes())
    budget=read('budget-profile.json')
    assert read('experiment.json')==read('protocol.json')['experiment']=={experiment!r}
    assert budget['solver_seconds'] is None and budget['jobs']=={budget['jobs']!r}
    assert [row['job'] for row in read('claimed-pending.json')['rows']]==budget['jobs']
""")
    from relay_region import install
    install(stage)
    import llm_identity
    llm_identity.install(stage)
    runpy.run_path(str(stage/'model_proxy.py'))['require_regional_ingress']()
    old=read(ROOT/'ready.json')['files']
    extra=[p.relative_to(stage).as_posix() for p in (stage/'budget-overlay').rglob('*.mjs')]+['transport-verification.json']
    write(stage/'ready.json',dict(passed=True,files={name:sha(stage/name) for name in set(old)|set(extra)}))
    shutil.copy2(Path(__file__),stage/'rerun-deployment.py')
    shutil.copy2(LOCAL/'tb2-pair-summary.py',stage/'pair-summary.py')
    subprocess.run([PY,'-B',stage/'campaign.py'],cwd=stage,check=True,timeout=80)
    stage.rename(RERUN)
    staging['atomic_json'](ROOT/'rerun.json',dict(shard=RERUN.name,jobs=budget['jobs'],
        task_ids=sorted(TASKS),prior_results_preserved=True,solver_seconds=None))
    subprocess.run([RERUN/'venv/bin/python','-B',RERUN/'dispatch.py','launch'],cwd=RERUN,check=True,timeout=100)


if __name__=='__main__':
    main()
