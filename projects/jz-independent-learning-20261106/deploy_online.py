"""Drain and replace only the three active MiniWoB learning runtimes.

Requires explicit invocation. Keeps active graphs, scores, sources, proposals,
the control arm and every cumulative accounting record. Probe candidates are
never read. No child process is signalled or killed.
"""
from pathlib import Path
import argparse
import copy
import json
import os
import hashlib
import re
import shutil
import signal
import subprocess
import sys
import time

ARMS = ('full', 'without_local', 'without_task')
WRAPPER = Path('/data/share/lizh639/cm-live-validation-20261103/run_with_credential.py')


def read(path):
    return json.loads(Path(path).read_bytes())


def save(path, value):
    path = Path(path)
    tmp = path.with_suffix(path.suffix + '.tmp')
    tmp.write_text(json.dumps(value, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    tmp.replace(path)


def cli(node, runtime, *args):
    return json.loads(subprocess.check_output([node, str(runtime / 'cli.mjs'), *args],
        text=True, encoding='utf-8', timeout=120))


def validate_spec(source_sha, target_sha, manifest):
    """Bind both source trees and every allowed change before touching processes."""
    sha = lambda value: isinstance(value, str) and re.fullmatch('[a-f0-9]{64}', value)
    if not sha(source_sha) or not sha(target_sha) or source_sha == target_sha:
        raise ValueError('distinct source and target SHA-256 pins required')
    if not isinstance(manifest, dict) or not isinstance(manifest.get('files'), dict) or not manifest['files']:
        raise ValueError('nonempty files/hash patch manifest required')
    for relative, expected in manifest['files'].items():
        if (not isinstance(relative, str) or '\\' in relative or ':' in relative or
                relative.startswith('/') or '..' in relative.split('/') or
                any(not part or part == '.' for part in relative.split('/')) or
                Path(relative).suffix not in ('.py', '.mjs') or not sha(expected)):
            raise ValueError('invalid confined source file in patch manifest')
    return {'source_sha256': source_sha, 'target_sha256': target_sha,
            'files': dict(manifest['files'])}


def changed_files(old, new):
    before = {row['path']: row['sha256'] for row in old['files']}
    after = {row['path']: row['sha256'] for row in new['files']}
    return {name for name in set(before) | set(after) if before.get(name) != after.get(name)}


def prepare(root, reviewed, staged, plan, spec):
    if reviewed.resolve() in (root.resolve(), (root / 'runtime').resolve(), staged.resolve()):
        raise ValueError('reviewed runtime must be a separate immutable directory')
    current = cli(plan['node'], root / 'runtime', 'lock')
    updated = cli(plan['node'], reviewed, 'lock')
    if current['sha256'] != plan['runtime_sha256'] or current['sha256'] != spec['source_sha256'] or updated['sha256'] != spec['target_sha256']:
        raise ValueError('runtime differs from the exact reviewed source pin')
    if changed_files(current, updated) != set(spec['files']):
        raise ValueError('change set differs from the reviewed patch manifest')
    for relative, expected in spec['files'].items():
        if hashlib.sha256((reviewed / relative).read_bytes()).hexdigest() != expected:
            raise ValueError('reviewed file differs from patch manifest: ' + relative)
    if not staged.exists():
        shutil.copytree(reviewed, staged, ignore=shutil.ignore_patterns('__pycache__'))
    if cli(plan['node'], staged, 'lock')['sha256'] != spec['target_sha256']:
        raise ValueError('staged runtime hash mismatch')
    return updated


def pending(root, launch):
    result = []
    for arm in ARMS:
        directory = root / 'arms' / arm
        state = read(directory / 'status.json')
        if state['status'] != 'running':
            raise ValueError(f'{arm} is {state["status"]}; no automatic handover')
        completed = {row.get('after_episode', (i + 1) * 10)
                     for i, row in enumerate(state['updates'])}
        for work in (directory / 'updates').iterdir():
            if work.name.isdigit() and int(work.name) not in completed and not (work / 'summary.json').exists():
                result.append((directory, work))
    return result


def ready(root, launch, children):
    commands = []
    for pid in children(launch['pid']):
        try:
            commands.append((Path('/proc') / str(pid) / 'cmdline').read_bytes().split(b'\0'))
        except FileNotFoundError:
            pass
    evaluator = os.fsencode(root / 'runtime' / 'ablation' / 'online' / 'evaluate.mjs')
    return pending_ready([work for _, work in pending(root, launch)], commands, evaluator)


def pending_ready(workspaces, commands, evaluator):
    for work in workspaces:
        # A two-lane batch can be between model calls or evaluations in its parent
        # thread. Wait for its committed top-level summary rather than replaying
        # the old single-evaluator recovery routine on a partial lane result.
        if (work / 'evaluations').is_dir() or (work / 'learning' / 'lanes.json').is_file() or any(
                (work / 'learning' / lane).exists() for lane in ('task', 'workflow')):
            return False
        if not (work / 'evaluation-result.json').is_file() and not any(
                evaluator in cmd and os.fsencode(work / 'background.json') in cmd for cmd in commands):
            return False
    return True


def launch_stream(root, plan, cadence, log):
    return subprocess.Popen([plan['python'], str(WRAPPER), plan['python'], '-u',
        str(root / 'stream_runner.py'), str(root), '--arms', *ARMS, '--resume',
        '--eight-after', *(str(cadence[a]) for a in ARMS), '--budget-limit-cny', '1000'],
        cwd=root, stdin=subprocess.DEVNULL, stdout=log, stderr=subprocess.STDOUT,
        start_new_session=True)


def handover(root, staged, archive, plan, launch, deadline, helpers, accounting, spec):
    children, alive, check_stop, recover_evaluation = helpers
    pid = launch['pid']
    lock = root / 'stream-runner.lock'
    if read(lock)['pid'] != pid or set(launch['arms']) != set(ARMS):
        raise ValueError('actual dispatcher identity differs')
    if launch['eight_after'] != {'full': 20, 'without_local': 20, 'without_task': 30}:
        raise ValueError('unexpected eight-task cadence')
    command = (Path('/proc') / str(pid) / 'cmdline').read_bytes().decode().split('\0')
    if str(root / 'stream_runner.py') not in command or str(root) not in command:
        raise ValueError('PID does not own this experiment dispatcher')
    if not ready(root, launch, children):
        return None
    os.kill(pid, signal.SIGSTOP)
    terminated = False
    try:
        while '\nState:\tT' not in (Path('/proc') / str(pid) / 'status').read_text():
            if time.monotonic() >= deadline:
                raise TimeoutError('dispatcher did not pause')
            time.sleep(.1)
        if not ready(root, launch, children):
            return None
        while any(alive(child) for child in children(pid)):
            check_stop(root)
            if time.monotonic() >= deadline:
                raise TimeoutError('in-flight workers did not drain; resuming original dispatcher')
            time.sleep(2)
        for directory, work in pending(root, launch):
            if not pending_ready([work], [], b''):
                raise ValueError('update is not a completed legacy evaluation; original dispatcher retained')
            if not (work / 'evaluation-result.json').is_file():
                raise ValueError('drained evaluator missing result; original dispatcher retained')
            recover_evaluation(root, plan, directory, work)
        archive.mkdir(exist_ok=False)
        audit = {}
        for arm in ARMS:
            directory = root / 'arms' / arm
            state = read(directory / 'status.json')
            scored = {row['index'] for row in state['results']}
            for episode in (directory / 'episodes').iterdir():
                if episode.is_dir() and episode.name.isdigit() and int(episode.name) not in scored:
                    result = read(episode / 'result.json')
                    if result.get('official_score') is None or result.get('error') or result.get('grading_error') or (
                            result.get('outcome_kind') == 'engineering_failure') or not (episode / 'batch-source.json').is_file():
                        raise ValueError(f'{arm}/{episode.name} cannot be adopted safely')
                    if result.get('outcome_kind') == 'resource_limit' and result.get('model_requests') == 0 and result.get('executed_batches') == 0:
                        raise ValueError(f'{arm}/{episode.name} is an unattempted budget stop')
            registry = directory / 'registry'
            original = read(registry / 'experience-store.json')
            if original['runtime_sha256'] != plan['runtime_sha256'] or (registry / '.experience-store.lock').exists():
                raise ValueError('registry writer/source changed while draining')
            validation = archive / (arm + '-validation')
            validation.mkdir()
            save(validation / 'experience-store.json', dict(original, runtime_sha256=spec['target_sha256']))
            old = cli(plan['node'], root / 'runtime', 'runtime-config', '--registry', str(registry), '--mode', 'enforce')
            new = cli(plan['node'], staged, 'runtime-config', '--registry', str(validation), '--mode', 'enforce')
            if dict(old, runtime_sha256=spec['target_sha256']) != new:
                raise ValueError('source migration would change active graph or experiences')
            shutil.copyfile(registry / 'experience-store.json', archive / (arm + '-registry.json'))
            audit[arm] = {'scored': len(scored), 'active': original['active'], 'versions': len(original['versions'])}
        check_stop(root)
        accounting(plan['shared_budget'])
        if cli(plan['node'], root / 'runtime', 'lock')['sha256'] != plan['runtime_sha256']:
            raise ValueError('original runtime changed while draining')
        if cli(plan['node'], staged, 'lock')['sha256'] != spec['target_sha256']:
            raise ValueError('staged runtime changed while draining')
        shutil.copyfile(root / 'plan.json', archive / 'plan.json')
        shutil.copyfile(root / 'stream-launch.json', archive / 'stream-launch.json')
        updated = dict(plan, runtime_sha256=spec['target_sha256'], resume_from_runtime_sha256=plan['runtime_sha256'])
        with (root / 'independent-learning-stream.log').open('x') as log:
            # Only the fully drained, stopped dispatcher is replaced.
            os.kill(pid, signal.SIGKILL)
            terminated = True
            try:
                lock.rename(archive / lock.name)
                (root / 'runtime').rename(archive / 'runtime')
                staged.rename(root / 'runtime')
                for arm in ARMS:
                    save(root / 'arms' / arm / 'registry' / 'experience-store.json',
                         read(archive / (arm + '-validation') / 'experience-store.json'))
                save(root / 'plan.json', updated)
                child = launch_stream(root, updated, launch['eight_after'], log)
            except Exception:
                if (archive / 'runtime').exists():
                    if (root / 'runtime').exists():
                        (root / 'runtime').rename(staged)
                    (archive / 'runtime').rename(root / 'runtime')
                for arm in ARMS:
                    save(root / 'arms' / arm / 'registry' / 'experience-store.json', read(archive / (arm + '-registry.json')))
                save(root / 'plan.json', read(archive / 'plan.json'))
                if lock.exists() and read(lock).get('pid') == pid:
                    lock.rename(archive / 'failed-handover-stream-runner.lock')
                launch_stream(root, plan, launch['eight_after'], log)
                raise
        return {'state': 'launched_pending_verification', 'pid': child.pid, 'old_pid': pid,
            'runtime_sha256': spec['target_sha256'], 'previous_runtime_sha256': plan['runtime_sha256'],
            'arms': audit, 'eight_after': launch['eight_after'], 'budget_limit_cny': 1000,
            'probe_candidate_imported': False, 'active_graphs_unchanged': True,
            'changes': sorted(spec['files'])}
    finally:
        if not terminated and alive(pid):
            os.kill(pid, signal.SIGCONT)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--root', type=Path, required=True)
    parser.add_argument('--reviewed-runtime', type=Path, required=True)
    parser.add_argument('--expected-source-sha', required=True)
    parser.add_argument('--expected-target-sha', required=True)
    parser.add_argument('--patch-manifest', type=Path, required=True)
    parser.add_argument('--prepare-only', action='store_true')
    parser.add_argument('--timeout-seconds', type=int, default=1800)
    args = parser.parse_args()
    spec = validate_spec(args.expected_source_sha, args.expected_target_sha, read(args.patch_manifest))
    if not 1 <= args.timeout_seconds <= 3600:
        raise ValueError('handover timeout must be between 1 and 3600 seconds')
    root = args.root.resolve()
    if root != Path('/data/share/lizh639/jz-live-validation-20261104/miniwob-restart-20261106'):
        raise ValueError('wrong effective experiment root')
    sys.path.insert(0, str(root))
    from switch_to_eight import children, alive, check_stop, recover_evaluation
    from stream_runner import accounting
    check_stop(root)
    if not os.environ.get(read(root / 'base-config.json')['api_key_env']):
        raise RuntimeError('invoke through the existing credential wrapper')
    if not WRAPPER.is_file():
        raise ValueError('credential wrapper unavailable')
    plan = read(root / 'plan.json')
    plan = copy.deepcopy(plan)
    plan['shared_budget'].update(total_limit_cny=1000, bucket_limit_cny=1000)
    accounting(plan['shared_budget'])
    staged = root / 'runtime-independent-learning-stage'
    archive = root / 'before-independent-learning'
    report = root / 'independent-learning-deployment.json'
    if archive.exists() or (report.exists() and read(report).get('state') != 'prepared'):
        raise ValueError('prior deployment attempt exists; inspect before proceeding')
    prepare(root, args.reviewed_runtime.resolve(), staged, plan, spec)
    save(report, {'state': 'prepared', 'runtime_sha256': spec['target_sha256'], 'changes': sorted(spec['files']), 'previous_runtime_sha256': spec['source_sha256']})
    if args.prepare_only:
        return
    deadline = time.monotonic() + args.timeout_seconds
    save(report, {'state': 'waiting_for_safe_window', 'runtime_sha256': spec['target_sha256']})
    try:
        while time.monotonic() < deadline:
            check_stop(root)
            launch = read(root / 'stream-launch.json')
            result = handover(root, staged, archive, plan, launch, deadline,
                (children, alive, check_stop, recover_evaluation), accounting, spec)
            if result:
                save(report, result)
                return
            time.sleep(5)
        raise TimeoutError('no safe window; original dispatcher retained')
    except Exception as error:
        save(report, {'state': 'failed', 'error': str(error), 'runtime_sha256': spec['target_sha256']})
        raise


if __name__ == '__main__':
    main()
