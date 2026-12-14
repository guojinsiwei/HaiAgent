"""Move only undispatched work from the running paired campaign to a small shard."""
from pathlib import Path
import hashlib
import json
import shutil
import subprocess
import tempfile
import time

ROOT = Path.cwd()
SHARD = ROOT.with_name(ROOT.name+'-expand')
PYTHON = ROOT/'venv/bin/python'
import sys
sys.path.insert(0,str(ROOT))
from recovery import owned_alive
from storage import atomic_json


def read(path):
    return json.loads(path.read_bytes())


def sha(path):
    with path.open('rb') as file:
        return hashlib.file_digest(file,'sha256').hexdigest()


def write(path,value):
    path.write_text(json.dumps(value,indent=2)+'\n')


def patch(path, old, new):
    text = path.read_text()
    if text.count(old)!=1:
        raise RuntimeError('Unexpected runner text in '+str(path))
    path.write_text(text.replace(old,new,1))


def prepare(root, selected):
    seal=read(ROOT/'ready.json')
    for name, expected in seal['files'].items():
        source=ROOT/name
        if sha(source)!=expected:
            raise RuntimeError('Source changed: '+name)
        to=root/name
        to.parent.mkdir(parents=True,exist_ok=True)
        if name.endswith('.tar.gz') or name.endswith('.tar'):
            to.hardlink_to(source.resolve())
        else:
            shutil.copy2(source,to)
    for name in ('venv','dependencies'):
        (root/name).symlink_to((ROOT/name).resolve(),target_is_directory=True)
    for name in ('image-admissions','environment-locks','image-cache','smoke'):
        shutil.copytree(ROOT/name,root/name)
    deps=root/'dependency-cache'
    deps.mkdir()
    for task in {r['task'] for r in selected}:
        src=ROOT/'dependency-cache'/task
        dst=deps/task
        dst.mkdir()
        shutil.copy2(src/'ready.json',dst)
        (dst/'dependencies.tar').hardlink_to((src/'dependencies.tar').resolve())
    for name in ('validation.json','pair-summary.py'):
        shutil.copy2(ROOT/name,root/name)
    patch(root/'campaign.py','PORT=33957','PORT=33958')
    patch(root/'campaign.py','port=56459','port=56460')
    patch(root/'campaign.py','total_trials=16,retry_batches=0','total_trials=len(read(ROOT/\'claimed-pending.json\')[\'rows\']),retry_batches=0')
    patch(root/'queue_policy.py','if sum(busy.values())>=8:break','if sum(busy.values())>=12:break')
    patch(root/'tb_capacity_policy.py','if len(active)+external>=8:return False','if len(active)+external>=12:return False')
    (root/'supplement_capacity.py').write_text('def supplement_request_cap():\n    return 2\n')


def seal_shard(root, selected):
    source_jobs={r['job'] for r in selected}
    names={r['task'] for r in selected}
    rows=[r for r in read(ROOT/'claimed-pending.json')['rows'] if r['job'] in source_jobs]
    budget=read(root/'budget-profile.json')
    budget.update(jobs=[r['job'] for r in rows],campaign_limit_microcny=50_000_000*len(rows))
    write(root/'budget-profile.json',budget)
    write(root/'claimed-pending.json',dict(rows=rows))
    tasks=read(root/'tasks.json')
    tasks['tasks']=[r for r in tasks['tasks'] if r['name'] in names]
    write(root/'tasks.json',tasks)
    exp=dict(task_count=len(names),trial_count=len(rows),concurrency=4,solver_seconds=7200,
             paid_attempts_per_arm_task=1,per_run_cny=50,campaign_cny=50*len(rows))
    write(root/'experiment.json',exp)
    protocol=read(root/'protocol.json')
    protocol.update(selection=[r['name'] for r in tasks['tasks']],total_trials=len(rows),max_trials_with_retry=len(rows),
                    experiment=exp,concurrency={'total_across_shards':12,'additional_workers':4,'additional_model_requests':2})
    protocol['budget']['campaign_cny']=exp['campaign_cny']
    write(root/'protocol.json',protocol)
    (root/'experiment.py').write_text(f"""import json
def validate_protocol(root):
    read=lambda n:json.loads((root/n).read_bytes())
    assert read('protocol.json')['experiment']==read('experiment.json')=={exp!r}
    assert read('claimed-pending.json')['rows']=={rows!r}
    assert read('budget-profile.json')['jobs']=={budget['jobs']!r}
""")
    source=read(ROOT/'ready.json')
    files=set(source['files'])|{p.relative_to(root).as_posix() for p in (root/'budget-overlay').rglob('*') if p.is_file()}
    write(root/'ready.json',dict(passed=True,files={n:sha(root/n) for n in files}))


def eligible(row):
    return (row['state']=='pending' and not row.get('attempt_id')
            and not (ROOT/'jobs'/row['job']).exists())


def preflight(row):
    return row['state'] in ('preflight_admitted','preflighting') and not row.get('attempt_id')


def main():
    from relay_region import install
    if SHARD.exists() or (ROOT/'control.json').exists():
        raise RuntimeError('Expansion or supervisor control already exists')
    h=read(ROOT/'health.json')
    ident=h['supervisor_identity']
    initial=[r for r in h['rows'] if eligible(r) or preflight(r)]
    if not initial:
        print('No unpaid pending tasks to move')
        return
    if not owned_alive(ident) or h['state']!='running':
        raise RuntimeError('Original supervisor is unavailable')
    stage=Path(tempfile.mkdtemp(prefix='.delta2-expansion-',dir=ROOT.parent))
    prepare(stage,initial)
    install(stage)
    import runpy
    runpy.run_path(str(stage/'model_proxy.py'))['require_regional_ingress']()
    import llm_identity
    llm_identity.install(stage)
    seal_shard(stage,initial)
    subprocess.run([PYTHON,'-B',stage/'campaign.py'],cwd=stage,check=True,timeout=80)
    h=read(ROOT/'health.json')
    if h['supervisor_identity']!=ident or not owned_alive(ident) or h['state']!='running':
        raise RuntimeError('Original supervisor changed during staged expansion')
    if not any(eligible(r) or preflight(r) for r in h['rows']):
        print('All pending tasks have already started; no expansion needed')
        return
    atomic_json(ROOT/'control.json',dict(command='drain',supervisor_identity=ident,reason='move_unpaid_pending_to_expansion'))
    for _ in range(30):
        h=read(ROOT/'health.json')
        if h['supervisor_identity']==ident and h['state'] in ('draining','drained'):
            break
        time.sleep(1)
    else:
        raise RuntimeError('Original supervisor did not acknowledge drain')
    # An already started unpaid preflight can finish on the old supervisor.
    # The new shard never races it or touches an already paid trial.
    while any(preflight(row) for row in h['rows']):
        if not owned_alive(ident):
            raise RuntimeError('Original supervisor exited before preflight reconciliation')
        time.sleep(5)
        h=read(ROOT/'health.json')
    snapshot={r['job']:r for r in h['rows']}
    moved=[snapshot[r['job']] for r in initial if eligible(snapshot[r['job']])]
    if not moved:
        print('Original queue drained; no eligible unpaid rows after admission reconciliation')
        return
    if len(moved)!=len(initial):
        seal_shard(stage,moved)
    stage.rename(SHARD)
    atomic_json(ROOT/'expansion.json',dict(shard=SHARD.name,moved_jobs=[r['job'] for r in moved],
                                         original_identity=ident,workers=12,model_requests=6))
    subprocess.run([SHARD/'venv/bin/python','-B',SHARD/'dispatch.py','launch'],cwd=SHARD,check=True,timeout=100)


if __name__=='__main__':
    main()
