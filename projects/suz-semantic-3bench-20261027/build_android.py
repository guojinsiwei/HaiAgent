"""Build an isolated Android runner from the active repaired baseline.

Preparation only: no Docker connection, environment startup, secret read or model
request occurs here. Run on the server after cohorts, SUZ, model config and the
shared zero-network runtime preflight have been frozen in this campaign directory.
"""
import argparse
import ast
import hashlib
import json
from pathlib import Path, PurePosixPath
import re
import shutil
import uuid

BASELINE = Path('/data/share/lizh639/opencua-baseline-516-20261026')
REQUIRED = ('worker.py', 'environments.py', 'action_bridge.py', 'cpu_contract.py',
            'instance_codec.py', 'android_controller.py', 'android_transport.py',
            'android_ready.py', 'android_ui.py', 'android_setup_guard.py', 'ui_capture.py')


def read(path):
    return json.loads(Path(path).read_text(encoding='utf-8'))


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def relative(value):
    if not isinstance(value, str) or '\\' in value:
        raise ValueError('Expected a POSIX relative path')
    p = PurePosixPath(value)
    if p.is_absolute() or not p.parts or '..' in p.parts or ':' in value:
        raise ValueError('Path must remain inside its frozen root')
    return Path(*p.parts)


def rows(manifest):
    value = manifest.get('tasks') if isinstance(manifest, dict) else manifest
    if not isinstance(value, list) or len(value) != 50:
        raise ValueError('Android cohort must contain exactly 50 frozen tasks')
    return value


def source_root(baseline):
    plan = read(baseline / 'repair2/fresh-plan.json')
    roots = {Path(row['root']).resolve() for row in plan.get('tasks', []) if row.get('benchmark') == 'androidworld'}
    expected = (baseline / 'androidworld-repair3').resolve()
    if roots != {expected}:
        raise ValueError('Active repair2 plan must resolve uniquely to androidworld-repair3')
    if not expected.is_relative_to(baseline.resolve()):
        raise ValueError('Baseline runtime escaped its root')
    dispatcher = (baseline / 'repair2/run_one.py').read_text(encoding='utf-8')
    if 'androidworld-repair3' not in dispatcher:
        raise ValueError('Dispatcher no longer names the inspected Android revision')
    return expected


def literal_assignment(source, name, path_call=False):
    for node in ast.parse(source).body:
        if isinstance(node, ast.Assign) and any(isinstance(t, ast.Name) and t.id == name for t in node.targets):
            value = node.value
            if path_call:
                if not isinstance(value, ast.Call) or not isinstance(value.func, ast.Name) or value.func.id != 'Path' or len(value.args) != 1:
                    raise ValueError('Unexpected secret-path declaration')
                value = value.args[0]
            result = ast.literal_eval(value)
            if isinstance(result, str) and result:
                return result
    raise ValueError('Missing literal runtime setting: ' + name)


def worker_source(source):
    # The latest repair initializes once. Do not silently regress to the old
    # evaluate/reset/setup cycle or change official task generation/scoring.
    tree = ast.parse(source)
    reset_calls = [n for n in ast.walk(tree) if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute)
                   and isinstance(n.func.value, ast.Name) and n.func.value.id == 'env' and n.func.attr == 'reset']
    if len(reset_calls) != 1 or 'setup_once' not in source:
        raise ValueError('Android source is not the single-setup repaired worker')
    source, count = re.subn(r"choices=\['opencua_baseline',\s*'suz'\]", "choices=['suz']", source)
    if count != 1:
        raise ValueError('Unexpected worker mode protocol')
    source, count = re.subn(r"('total_limit_cny'\s*:\s*)(?:4128|320)(?!\d)", r'\g<1>1200', source)
    if count != 1 or "'bucket_limit_cny':8" not in source or 'budget_cny=8' not in source:
        raise ValueError('Unexpected worker budget protocol')
    if source.count('verify_runtime(directory)') != 1:
        raise ValueError('Unexpected runtime preflight protocol')
    # The runtime smoke owns an empty output folder, separate from worker status.
    source = source.replace('verify_runtime(directory)', "verify_runtime(directory/'runtime')")
    compile(source, 'worker.py', 'exec')
    return source


LAUNCHER = r'''"""Android-only SUZ trials in this independent campaign; stopped containers are retained."""
import argparse, hashlib, json, sys, time, uuid
from pathlib import Path
import docker
from docker.types import Mount

ROOT = Path(__file__).resolve().parent
CAMPAIGN = ROOT.parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / 'harness')]
from cpu_contract import validate_cpu_host
from runtime_guard import install_docker_reads, startup_slot, create_named, start_known, wait_exit, cleanup

ANDROID = __ANDROID_IMAGE__
SECRET = Path(__SECRET_PATH__)
LABELS = {'owner': 'lizh639', 'experiment': 'suz-semantic-3bench-20261027', 'benchmark': 'androidworld'}
install_docker_reads()
CLIENT = docker.from_env(timeout=300)

def read(path): return json.loads(Path(path).read_text())
def write(path, value):
    temp = path.with_suffix('.tmp'); temp.write_text(json.dumps(value, indent=2)); temp.replace(path)

def task_paths():
    manifest = read(ROOT / 'task-manifest.json')
    rows = manifest['tasks'] if isinstance(manifest, dict) else manifest
    return {(ROOT / row['path']).resolve() for row in rows}

def fingerprint(benchmark='androidworld'):
    if benchmark != 'androidworld': raise ValueError('Android runner only')
    h = hashlib.sha256()
    lock = read(ROOT / 'source-lock.json')
    for name, expected in sorted(lock['files'].items()):
        raw = (CAMPAIGN / 'SUZ' / name).read_bytes()
        if hashlib.sha256(raw).hexdigest() != expected: raise RuntimeError('SUZ source lock mismatch: ' + name)
        h.update(name.encode()); h.update(raw)
    files = [*ROOT.joinpath('harness').glob('*.py'), ROOT / 'runtime_guard.py', ROOT / 'launch.py',
             ROOT / 'model-config.json', ROOT / 'source-lock.json', ROOT / 'task-manifest.json', *task_paths()]
    for path in sorted(files):
        h.update(str(path.relative_to(ROOT)).encode()); h.update(path.read_bytes())
    h.update(CLIENT.images.get(ANDROID).id.encode())
    return h.hexdigest()

def trial(benchmark, path, mode='suz', preflight=False):
    if benchmark != 'androidworld' or mode != 'suz': raise ValueError('This campaign runs only Android SUZ')
    path = Path(path).resolve()
    if path not in task_paths(): raise ValueError('Task is outside the frozen cohort')
    task = read(path); task_id = task['id']; identity = fingerprint()
    out = ROOT / ('preflight' if preflight else 'runs') / 'androidworld' / 'suz' / task_id
    if out.exists():
        if preflight and (out / 'deployment.json').exists():
            old = read(out / 'deployment.json')
            if old.get('status') == 'preflight_passed' and old.get('fingerprint') == identity: return old
        raise RuntimeError('Preserve existing attempt; refusing replay: ' + str(out))
    if not preflight:
        gate = read(ROOT / 'ready-androidworld.json')
        if not gate.get('passed') or gate.get('fingerprint') != identity:
            raise RuntimeError('New campaign preflight is absent or stale')
    out.mkdir(parents=True)
    record = dict(task=task_id, mode='suz', benchmark='androidworld', preflight=preflight,
                  started=time.time(), fingerprint=identity)
    worker = None
    try:
        # Exact bytes preserve the frozen task parameters and instance seed.
        (out / 'task.json').write_bytes(path.read_bytes())
        volumes = {str(ROOT): {'bind': '/campaign', 'mode': 'ro'},
                   str(out): {'bind': '/output', 'mode': 'rw'},
                   str(ROOT / 'harness'): {'bind': '/opt/harness', 'mode': 'ro'}}
        if not preflight:
            volumes[str(SECRET)] = {'bind': '/secret/api-key', 'mode': 'ro'}
            volumes[str(CAMPAIGN / 'accounting')] = {'bind': '/accounting', 'mode': 'rw'}
        mounts = [Mount(target='/campaign/SUZ', source=str(CAMPAIGN / 'SUZ'), type='bind', read_only=True),
                  Mount(target='/opt/SUZ', source=str(CAMPAIGN / 'SUZ'), type='bind', read_only=True)]
        command = ['python', '-u', '/opt/harness/worker.py', '--benchmark', 'androidworld',
                   '--task', '/output/task.json', '--mode', 'suz']
        if preflight: command.append('--preflight')
        options = dict(name='suz-semantic-android-' + uuid.uuid4().hex[:14], command=command,
            detach=True, runtime='runc', labels=LABELS, volumes=volumes, mounts=mounts,
            environment={'CUDA_VISIBLE_DEVICES': '', 'NVIDIA_VISIBLE_DEVICES': 'void',
                         'PYTHONPATH': '/campaign/SUZ:/opt/SUZ:/opt/harness'},
            mem_limit='8g', nano_cpus=6_000_000_000, shm_size='1g', devices=['/dev/kvm:/dev/kvm:rwm'])
        # Coordinate the existing cold-start lock without editing its implementation.
        with startup_slot('suz-semantic-androidworld-boot'):
            worker = create_named(CLIENT, ANDROID, **options)
            worker.reload(); validate_cpu_host(worker.attrs['HostConfig'])
            start_known(worker)
            record.update(worker=worker.name, image=worker.image.id)
            write(out / 'deployment.json', record)
            deadline = time.monotonic() + 1800
            while time.monotonic() < deadline:
                try: state = read(out / 'worker-status.json')
                except (FileNotFoundError, json.JSONDecodeError): state = {}
                if state.get('stage') in ['running', 'grading', 'completed', 'preflight_passed', 'engineering_failure']: break
                worker.reload()
                if worker.status in ['exited', 'dead']: break
                time.sleep(5)
            else: raise RuntimeError('Android setup deadline exceeded; container retained')
        exit_info = wait_exit(worker, 1800 if preflight else 8500)
        result = read(out / 'result.json') if (out / 'result.json').exists() else {}
        state = read(out / 'worker-status.json') if (out / 'worker-status.json').exists() else {}
        if exit_info.get('StatusCode') != 0: raise RuntimeError('Worker exit: ' + str(exit_info))
        if preflight:
            if not result.get('passed') or result.get('model_calls') != 0 or state.get('stage') != 'preflight_passed':
                raise RuntimeError('Android preflight failed: ' + str(state.get('error', state.get('stage'))))
            score = result.get('official_score')
            if not isinstance(score, (int, float)) or not 0 <= score <= 1:
                raise RuntimeError('Representative official scoring check did not complete')
        elif result.get('official_score') is None or result.get('error') or result.get('grading_error'):
            raise RuntimeError('Android execution or grading failed: ' + str(result or state))
        record.update(status='preflight_passed' if preflight else 'completed', result=result)
    except Exception as exc:
        record.update(status='engineering_failure', error=type(exc).__name__ + ': ' + str(exc)[:1000])
    finally:
        cleanup(worker, out)
        record['finished'] = time.time(); write(out / 'deployment.json', record)
    if preflight and record['status'] == 'preflight_passed':
        write(ROOT / 'ready-androidworld.json', dict(passed=True, fingerprint=identity, time=time.time(),
            scope='representative_environment_preflight', representative_task=task_id, model_calls=0,
            official_score=record['result']['official_score']))
    return record

def main():
    parser = argparse.ArgumentParser(); parser.add_argument('--task', required=True); parser.add_argument('--preflight', action='store_true')
    args = parser.parse_args(); path = Path(args.task)
    if not path.is_absolute(): path = ROOT / path
    result = trial('androidworld', path, 'suz', args.preflight)
    print(json.dumps({k: result.get(k) for k in ['task', 'status', 'error', 'fingerprint']}), flush=True)
    if result['status'] == 'engineering_failure': raise SystemExit(1)

if __name__ == '__main__': main()
'''


def build(campaign, baseline=BASELINE):
    campaign, baseline = Path(campaign).resolve(), Path(baseline).resolve()
    if campaign.is_relative_to(baseline) or baseline.is_relative_to(campaign):
        raise ValueError('Campaign and existing baseline must be independent directories')
    target = campaign / 'environments/androidworld'
    if target.exists():
        raise FileExistsError('Refusing to replace existing Android deployment: ' + str(target))
    origin = source_root(baseline)
    for name in REQUIRED:
        if not (origin / 'harness' / name).is_file(): raise FileNotFoundError(name)
    worker = worker_source((origin / 'harness/worker.py').read_text(encoding='utf-8'))
    launch = (origin / 'launch.py').read_text(encoding='utf-8')
    image = literal_assignment(launch, 'ANDROID')
    secret_path = literal_assignment(launch, 'SECRET', path_call=True)  # Never open this file.
    lock = read(campaign / 'source-lock.json')
    if not isinstance(lock.get('files'), dict): raise ValueError('source-lock.files must map SUZ-relative files to SHA256')
    for required in ['src/semantic-trace.mjs', 'src/controller.mjs', 'src/rpc.mjs', 'src/snapshot-file.mjs', 'python/suz_agent.py']:
        if required not in lock['files']: raise ValueError('Missing new SUZ source lock entry: ' + required)
    for name, expected in lock['files'].items():
        path = campaign / 'SUZ' / relative(name)
        if not path.resolve().is_relative_to((campaign / 'SUZ').resolve()) or sha(path) != expected:
            raise ValueError('SUZ source lock mismatch: ' + name)
    model = read(campaign / 'model-config.json')
    if any(key in model for key in ['api_key', 'secret', 'password', 'token']):
        raise ValueError('Model config must reference a key environment variable, not contain credentials')
    model.update(mode='suz', budget_cny=8, external_vlm_adapter=True, coordinate_type='absolute', semantic_completion_audit=True)
    model.pop('shared_budget', None)  # The per-task worker constructs the independent 1200/8 ledger contract.
    preflight = campaign / 'runtime_preflight.py'
    compile(preflight.read_text(encoding='utf-8'), str(preflight), 'exec')
    cohort = campaign / 'cohorts/androidworld'
    manifest = read(cohort / 'manifest.json'); tasks = rows(manifest)
    task_files, ids = {}, set()
    for row in tasks:
        rel = relative(row['path'])
        if rel.parts[0] != 'tasks' or rel.suffix != '.json': raise ValueError('Task paths must be JSON files below tasks/')
        path = cohort / rel
        if not path.resolve().is_relative_to(cohort.resolve()): raise ValueError('Frozen task escaped cohort root')
        spec = read(path); task_id = spec['id']
        if not isinstance(task_id, str) or not re.fullmatch(r'[A-Za-z0-9_.-]+', task_id) or task_id in {'.', '..'}:
            raise ValueError('Invalid Android task ID')
        if task_id in ids or str(rel) in task_files: raise ValueError('Duplicate frozen Android task')
        ids.add(task_id)
        digest = sha(path)
        if row.get('sha256', digest) != digest: raise ValueError('Frozen task hash mismatch')
        task_files[str(rel)] = (path, digest)
    target.parent.mkdir(parents=True, exist_ok=True)
    stage = target.parent / ('.androidworld-build-' + uuid.uuid4().hex)
    stage.mkdir(); (stage / 'harness').mkdir()
    # Docker needs this mountpoint before mounting the parent /campaign read-only.
    (stage / 'SUZ').mkdir()
    source_hashes = {}
    for path in sorted((origin / 'harness').glob('*.py')):
        if path.is_symlink(): raise ValueError('Unexpected symlink in source harness')
        shutil.copy2(path, stage / 'harness' / path.name)
        source_hashes['harness/' + path.name] = sha(path)
    (stage / 'harness/worker.py').write_text(worker, encoding='utf-8')
    shutil.copy2(preflight, stage / 'harness/runtime_preflight.py')
    guard = baseline / 'repair2/runtime_guard.py'
    shutil.copy2(guard, stage / 'runtime_guard.py')
    source_hashes['shared_runtime_guard.py'] = sha(guard)
    (stage / 'launch.py').write_text(LAUNCHER.replace('__ANDROID_IMAGE__', repr(image)).replace('__SECRET_PATH__', repr(secret_path)), encoding='utf-8')
    (stage / 'model-config.json').write_text(json.dumps(model, indent=2), encoding='utf-8')
    shutil.copy2(campaign / 'source-lock.json', stage / 'source-lock.json')
    shutil.copy2(cohort / 'manifest.json', stage / 'task-manifest.json')
    for name, (path, digest) in task_files.items():
        destination = stage / name; destination.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(path, destination)
        if sha(destination) != digest: raise ValueError('Copied task hash mismatch')
    for path in [stage / 'launch.py', stage / 'runtime_guard.py', *stage.joinpath('harness').glob('*.py')]:
        compile(path.read_text(encoding='utf-8'), str(path), 'exec')
    receipt = dict(source_root=str(origin), target=str(target), tasks=len(tasks), mode='suz',
        total_limit_cny=1200, task_limit_cny=8, image=image, source_hashes=source_hashes,
        task_hashes={name: digest for name, (_, digest) in task_files.items()},
        source_lock_sha256=sha(campaign / 'source-lock.json'),
        shared_cold_start_guard=str(guard), model_calls=0, deployed=False,
        unchanged=['official task params and seeds', 'environment controller', 'action translation', 'official scoring'],
        adaptations=['new independent launcher and identity', 'suz-only mode and 1200/8 accounting',
                     'new zero-network five-role runtime preflight', 'read-only SUZ bindings at both container paths'])
    (stage / 'build-receipt.json').write_text(json.dumps(receipt, indent=2), encoding='utf-8')
    stage.rename(target)
    (campaign / 'accounting').mkdir(exist_ok=True)
    return receipt


def main():
    parser = argparse.ArgumentParser(); parser.add_argument('--campaign-root', type=Path, default=Path(__file__).resolve().parent)
    parser.add_argument('--baseline-root', type=Path, default=BASELINE)
    args = parser.parse_args(); result = build(args.campaign_root, args.baseline_root)
    print(json.dumps({key: result[key] for key in ['source_root', 'target', 'tasks', 'mode', 'model_calls', 'deployed']}, indent=2))


if __name__ == '__main__': main()
