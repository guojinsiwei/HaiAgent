"""Prepare an isolated without_local v2 stream; never launch or edit the old run.

Run on the server after uploading the frozen runtime into NEW/runtime. The
existing paired manifest is copied byte-for-byte, including its immutable task
file references. Every result and registry write belongs to the new root.
"""
from pathlib import Path
import ast
import hashlib
import json
import re
import shutil
import sqlite3
import subprocess
import time

BASE = Path('/data/share/lizh639/jz-live-validation-20261104')
OLD = BASE / 'osworld-cpu-200-20261106'
NEW = BASE / 'osworld-without-local-v2-20261107'
SOURCE_SHA = 'cf2039f36b28e5764af48c682a51fc1ae0574bf32db67ecc44a7bb4b84af7533'
LEDGER = BASE / 'osworld-online-100-20261106/budget.sqlite'


def read(path):
    return json.loads(path.read_bytes())


def save_new(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open('x', encoding='utf-8') as stream:
        json.dump(value, stream, ensure_ascii=False, indent=2)
        stream.write('\n')


def transform_runner(source, pins):
    old_root = "ROOT = Path('/data/share/lizh639/jz-live-validation-20261104/osworld-cpu-200-20261106')"
    if source.count(old_root) != 1:
        raise ValueError('unexpected runner root declaration')
    source = source.replace(old_root, f'ROOT = Path({str(NEW)!r})')
    source, count = re.subn(r'^PINS = \{.*?^\}', 'PINS = ' + repr(pins), source,
                           count=1, flags=re.MULTILINE | re.DOTALL)
    if count != 1:
        raise ValueError('runner pins declaration missing')
    source = source.replace("ARMS = ('full', 'without_local', 'without_task', 'without_collaboration')",
                            "ARMS = ('without_local',)")
    if 'MAXIMUM_CAP = 5000' not in source:
        raise ValueError('unexpected runner maximum cap')
    source = source.replace('MAXIMUM_CAP = 5000', 'MAXIMUM_CAP = 1000')
    # New root has no inherited launch records. A future orphan-run resume must
    # check only launches that actually exist, while still rejecting live parents.
    source = source.replace("if running_pid(native.read(ROOT / name)['pid']):",
                            "if (ROOT / name).exists() and running_pid(native.read(ROOT / name)['pid']):")
    # Apply an explicit per-arm stop even when invoked directly by an operator.
    old = "    armroot = ROOT / 'arms' / arm\n    native.check_stop(ROOT)"
    new = ("    armroot = ROOT / 'arms' / arm\n"
           "    native_original_check_stop = native.check_stop\n"
           "    def scoped_check_stop(root):\n"
           "        native_original_check_stop(root)\n"
           "        native_original_check_stop(armroot)\n"
           "    native.check_stop = scoped_check_stop\n"
           "    native.check_stop(ROOT)")
    if source.count(old) != 1:
        raise ValueError('runner main entry differs')
    source = source.replace(old, new)
    ast.parse(source)
    return source


def main():
    runtime = NEW / 'runtime'
    if not (runtime / 'cli.mjs').is_file():
        raise ValueError('upload runtime before preparing stream')
    if (NEW / 'plan.json').exists() or (NEW / 'arms').exists():
        raise ValueError('new experiment already prepared; refusing overwrite')
    original_plan = read(OLD / 'plan.json')
    node = original_plan['node']

    def cli(*args):
        return json.loads(subprocess.check_output([node, str(runtime / 'cli.mjs'), *args], text=True))

    lock = cli('lock')
    if lock['sha256'] != SOURCE_SHA:
        raise ValueError('uploaded runtime does not match the reviewed local repair')
    with sqlite3.connect(LEDGER.as_uri() + '?mode=ro', uri=True) as db:
        limits = dict(db.execute('SELECT name,amount FROM limits'))
        if limits.get('total') != 1000 or limits.get('bucket:osworld_ablation') != 1000:
            raise ValueError('shared cap changed; reconcile the existing authorization before preparing')
        accounting = db.execute('SELECT status,COUNT(*),SUM(charge) FROM calls GROUP BY status').fetchall()
    manifest = read(OLD / 'manifest.json')
    if len(manifest['tasks']) != 200 or manifest['per_arm'] != 200 or manifest['batch_size'] != 8:
        raise ValueError('paired task schedule differs')
    if [p['after_episode'] for p in manifest['checkpoints']] != list(range(8, 200, 8)):
        raise ValueError('eight-task checkpoints differ')
    for name in ('manifest.json', 'base-config.json'):
        shutil.copyfile(OLD / name, NEW / name)
    plan = dict(original_plan, runtime=str(runtime), runtime_sha256=SOURCE_SHA,
                episode_workers_per_arm=2)
    plan['shared_budget'] = dict(plan['shared_budget'], path=str(LEDGER),
                                total_limit_cny=1000, bucket_limit_cny=1000)
    save_new(NEW / 'plan.json', plan)
    original_auth = read(OLD / 'authorization.json')
    if original_auth.get('gpu') is not False or original_auth.get('budget_cny') != 1000:
        raise ValueError('original authorization differs')
    save_new(NEW / 'authorization.json', dict(original_auth,
        restart_authorization='User requested repaired without_local rerun; preserve old results separately',
        original_root=str(OLD), arm='without_local', shared_cumulative_budget=True,
        old_results_included=False, time=time.time()))
    shutil.copyfile(OLD / 'stream_runner.py', NEW / 'stream_runner.py')
    recovery = (OLD / 'recover_boot.py').read_text()
    recovery = recovery.replace(str(OLD), str(NEW))
    ast.parse(recovery)
    (NEW / 'recover_boot.py').write_text(recovery, encoding='utf-8')
    pins = {key: plan[key] for key in ('runtime_sha256','base_config_sha256','manifest_sha256')}
    original_runner = (OLD / 'overnight-20261107/jz_overnight_runner.py').read_text()
    runner = transform_runner(original_runner, pins)
    (NEW / 'run_without_local.py').write_text(runner, encoding='utf-8')
    armroot = NEW / 'arms/without_local'
    cli('init', '--registry', str(armroot / 'registry'), '--main-workflow', 'yes')
    initial = cli('runtime-config', '--registry', str(armroot / 'registry'), '--mode', 'enforce')
    old_initial = read(OLD / 'arms/without_local/initial.json')
    if initial['config'].get('experiences') or initial['config']['workflow'] != old_initial['config']['workflow']:
        raise ValueError('new arm must start with empty experience and identical initial Graph')
    save_new(armroot / 'initial.json', initial)
    save_new(armroot / 'status.json', {'arm':'without_local', 'status':'stopped', 'results':[],
        'updates':[], 'skips':[], 'target_per_arm':200, 'episode_workers':2,
        'ablation_definition':'current_context_only_v1', 'original_results_included':False})
    (armroot / 'recovery.lock').touch(exist_ok=False)
    for name in ('episodes', 'updates'):
        (armroot / name).mkdir()
    save_new(NEW / 'preflight.json', {'status':'prepared_not_started', 'runtime_sha256':SOURCE_SHA,
        'manifest_sha256':plan['manifest_sha256'], 'base_config_sha256':plan['base_config_sha256'],
        'workers':2, 'target':200, 'checkpoints':24, 'gpu':False,
        'initial_graph_matches_original':True, 'empty_experience':True,
        'ledger':str(LEDGER), 'ledger_before':accounting, 'ledger_mutated':False,
        'runner_sha256':hashlib.sha256(runner.encode()).hexdigest(), 'time':time.time()})
    print(json.dumps({'prepared':str(NEW), 'runtime_sha256':SOURCE_SHA,
                      'command':[plan['python'], str(NEW / 'run_without_local.py'), 'without_local']}))


if __name__ == '__main__':
    main()
