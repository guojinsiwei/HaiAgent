"""Prepare the five selected TaoToken tasks from a frozen, locally tested source bundle."""
import argparse
import importlib.util
import json
import os
import re
import shutil
import subprocess
import tarfile
import tempfile
from pathlib import Path


HERE = Path(__file__).resolve().parent
HOME = Path('/mnt/sdb/home/lizh639')
PARENT = HOME / 'tb2-hld-v7-count-evidence-eight-7dbec88c91fe-9741744785ec-runtime-lock1'
TASKS = ('path-tracing', 'bn-fit-modify', 'headless-terminal', 'pytorch-model-recovery', 'log-summary-date-ranges')
COUNT = len(TASKS)
PROXY_PORT = 33851
BUDGET_PORT = 55851
SELECTION = 'Five tasks from the preceding eight-task campaign with recorded V7 controls.'


def read(path):
    return json.loads(path.read_bytes())


def write(path, data):
    path.write_text(json.dumps(data, indent=2) + '\n')


def subset(rows, key):
    selected = [row for row in rows if row[key] in TASKS]
    assert [row[key] for row in selected] == list(TASKS)
    return selected


def replace_once(path, before, after):
    text = path.read_text()
    assert text.count(before) == 1, (path, before)
    path.write_text(text.replace(before, after))


def configure(root):
    task_file = read(root/'tasks.json')
    task_file['tasks'] = subset(task_file['tasks'], 'name')
    write(root/'tasks.json', task_file)
    historical = read(root/'historical-control.json')
    historical.update(tasks=subset(historical['tasks'], 'name'), selection=SELECTION)
    write(root/'historical-control.json', historical)
    rows = subset(read(root/'claimed-pending.json')['rows'], 'task')
    assert all(row['state'] == 'pending' and row['arm'] == 'hld-new' for row in rows)
    write(root/'claimed-pending.json', {'rows': rows})
    disks = read(root/'disk-reservations.json')
    write(root/'disk-reservations.json', {task: disks[task] for task in TASKS})
    experiment = read(root/'experiment.json')
    assert experiment['per_run_cny'] == 20 and experiment['solver_seconds'] == 7200
    experiment.update(task_count=COUNT, trial_count=COUNT, concurrency=COUNT, campaign_cny=COUNT*20)
    write(root/'experiment.json', experiment)
    budget = read(root/'budget-profile.json')
    jobs = [r['job'] for r in rows]
    assert all(job in budget['jobs'] for job in jobs)
    assert (budget['requests_per_task'], budget['tools_per_task'], budget['solver_seconds'],
            budget['task_limit_microcny']) == (400,600,7200,20_000_000)
    budget.update(campaign_limit_microcny=COUNT*20_000_000, jobs=jobs)
    write(root/'budget-profile.json', budget)
    protocol = read(root/'protocol.json')
    assert protocol['model'] == 'deepseek-flash' and not protocol['thinking'] and protocol['temperature'] == 0
    protocol.update(selection=list(TASKS), historical_exposure=SELECTION, total_trials=COUNT,
                    max_trials_with_retry=COUNT, concurrency=dict(total=COUNT,per_method=COUNT), experiment=experiment)
    protocol['budget']['campaign_cny'] = COUNT*20
    write(root/'protocol.json', protocol)

    old_tasks = [r['name'] for r in read(PARENT/'tasks.json')['tasks']]
    layout = lambda tasks: [(t, 'hld-new', 'first') for t in tasks]
    replace_once(root/'experiment.py', repr(layout(old_tasks)), repr(layout(TASKS)))
    replace_once(root/'experiment.py', 'TASKS='+repr(old_tasks), 'TASKS='+repr(list(TASKS)))
    replace_once(root/'experiment.py', 'EXPECTED='+repr(read(PARENT/'experiment.json')), 'EXPECTED='+repr(experiment))
    for name, old, new in [
        ('queue_policy.py', 'sum(busy.values())>=8', f'sum(busy.values())>={COUNT}'),
        ('queue_policy.py', "busy[r['arm']]<8", f"busy[r['arm']]<{COUNT}"),
        ('tb_capacity_policy.py', 'len(active)>=8', f'len(active)>={COUNT}'),
        ('campaign.py', 'len(active)>=8', f'len(active)>={COUNT}'),
        ('campaign.py', 'total_trials=8,retry_batches=0,total_concurrency=8',
         f'total_trials={COUNT},retry_batches=0,total_concurrency={COUNT}'),
        ('campaign.py', 'PORT=33581', f'PORT={PROXY_PORT}'),
        ('campaign.py', 'BudgetService(ROOT,port=55943)', f'BudgetService(ROOT,port={BUDGET_PORT})')
    ]:
        replace_once(root/name, old, new)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('bundle', type=Path)
    parser.add_argument('tree')
    args = parser.parse_args()
    assert re.fullmatch(r'[0-9a-f]{64}', args.tree)
    with tarfile.open(args.bundle) as bundle:
        lock = json.load(bundle.extractfile('verification/source-lock.json'))
        assert lock['candidate'] == args.tree
    parent_tree = read(PARENT/'protocol.json')['candidate_source_tree']
    assert parent_tree == '7dbec88c91fe61575c36ee64539faeb898cf06efc1402b3d1d0216fe49fac400'
    assert lock['parent'] == parent_tree, 'The five-task candidate must derive from the scored 0.977 run'
    final = HOME/f'tb2-hld-trajectory-five-{args.tree[:12]}-taotoken'
    assert not final.exists()
    # Keep the historical wrapper's preliminary check inside the private staging
    # directory. Publish the new root only after its five-task seal validates.
    stage = Path(tempfile.mkdtemp(prefix='.tb2-trajectory-five-', dir=HOME))
    spec = importlib.util.spec_from_file_location('frozen_runtime', HERE/'deploy-count8.py')
    runtime = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(runtime)
    runtime.TREE, runtime.ROOT, runtime.PARENT = args.tree, stage, PARENT
    runtime.METHOD = 'HLD V7 trajectory repair '+args.tree[:12]
    excluded = {'hld-new.tar.gz', 'algorithm-source-lock.json', 'protocol.json'}
    for name in set(read(PARENT/'ready.json')['files']) - excluded:
        shutil.copy2(PARENT/name, stage/name)
    shutil.copytree(PARENT/'dependencies',stage/'dependencies',symlinks=True)
    for folder in ('dependency-cache','image-cache','environment-locks'):
        (stage/folder).mkdir()
    for task in TASKS:
        shutil.copytree(PARENT/'image-cache'/task,stage/'image-cache'/task)
        shutil.copy2(PARENT/'environment-locks'/(task+'.json'),stage/'environment-locks'/(task+'.json'))
        cache=stage/'dependency-cache'/task
        cache.mkdir()
        manifest=read(PARENT/'dependency-cache'/task/'ready.json')
        archive=PARENT/'dependency-cache'/task/'dependencies.tar'
        assert archive.stat().st_size==manifest['bytes']
        os.link(archive,cache/'dependencies.tar')
        shutil.copy2(PARENT/'dependency-cache'/task/'ready.json',cache/'ready.json')
    (stage/'venv').symlink_to((PARENT/'venv').resolve(), target_is_directory=True)
    runtime.prepare(args.bundle,resume_stage=True)
    configure(stage)
    ready=read(stage/'ready.json')
    write(stage/'ready.json',{'passed':True,'files':{name:runtime.digest(stage/name) for name in ready['files']}})
    subprocess.run([str(stage/'venv/bin/python'),str(stage/'campaign.py')],cwd=stage,check=True)
    validation=read(stage/'validation.json')
    validation.update(tasks=list(TASKS),concurrency=COUNT,campaign_cny=100,endpoint=read(stage/'budget-profile.json')['endpoint'])
    write(stage/'validation.json',validation)
    stage.rename(final)
    print(final,flush=True)


if __name__ == '__main__':
    main()
