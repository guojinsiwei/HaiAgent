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
import shutil
import signal
import subprocess
import sys
import time

ARMS = ('full', 'without_local', 'without_task')
FILES = {'lib/experience-store.mjs', 'lib/workflow-proposal.mjs',
         'yz_source/python/batch_learning.py', 'yz_source/python/collaboration_learning.py',
         'yz_source/src/main-workflow.mjs', 'yz_source/tests/main-workflow.test.mjs'}
EXPECTED_SHA = '8d84df96bb35e89539d06a23ace0374f89317f967b85992aa143a70366d5dd9d'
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


def changed_files(old, new):
    before = {row['path']: row['sha256'] for row in old['files']}
    after = {row['path']: row['sha256'] for row in new['files']}
    return {name for name in set(before) | set(after) if before.get(name) != after.get(name)}


def prepare(root, reviewed, staged, plan):
    current = cli(plan['node'], root / 'runtime', 'lock')
    updated = cli(plan['node'], reviewed, 'lock')
    if current['sha256'] != plan['runtime_sha256'] or updated['sha256'] != EXPECTED_SHA:
        raise ValueError('runtime differs from the exact reviewed source pin')
    if changed_files(current, updated) != FILES:
        raise ValueError('change set differs from the six reviewed files')
    if not staged.exists():
        shutil.copytree(reviewed, staged, ignore=shutil.ignore_patterns('__pycache__'))
    if cli(plan['node'], staged, 'lock')['sha256'] != EXPECTED_SHA:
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
    return all((work / 'evaluation-result.json').exists() or any(
        evaluator in cmd and os.fsencode(work / 'background.json') in cmd for cmd in commands)
        for _, work in pending(root, launch))


def launch_stream(root, plan, cadence, log):
    return subprocess.Popen([plan['python'], str(WRAPPER), plan['python'], '-u',
        str(root / 'stream_runner.py'), str(root), '--arms', *ARMS, '--resume',
        '--eight-after', *(str(cadence[a]) for a in ARMS), '--budget-limit-cny', '1000'],
        cwd=root, stdin=subprocess.DEVNULL, stdout=log, stderr=subprocess.STDOUT,
        start_new_session=True)


def handover(root, staged, archive, plan, launch, deadline, helpers, accounting):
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
            save(validation / 'experience-store.json', dict(original, runtime_sha256=EXPECTED_SHA))
            old = cli(plan['node'], root / 'runtime', 'runtime-config', '--registry', str(registry), '--mode', 'enforce')
            new = cli(plan['node'], staged, 'runtime-config', '--registry', str(validation), '--mode', 'enforce')
            if dict(old, runtime_sha256=EXPECTED_SHA) != new:
                raise ValueError('source migration would change active graph or experiences')
            shutil.copyfile(registry / 'experience-store.json', archive / (arm + '-registry.json'))
            audit[arm] = {'scored': len(scored), 'active': original['active'], 'versions': len(original['versions'])}
        check_stop(root)
        accounting(plan['shared_budget'])
        if cli(plan['node'], root / 'runtime', 'lock')['sha256'] != plan['runtime_sha256']:
            raise ValueError('original runtime changed while draining')
        if cli(plan['node'], staged, 'lock')['sha256'] != EXPECTED_SHA:
            raise ValueError('staged runtime changed while draining')
        shutil.copyfile(root / 'plan.json', archive / 'plan.json')
        shutil.copyfile(root / 'stream-launch.json', archive / 'stream-launch.json')
        updated = dict(plan, runtime_sha256=EXPECTED_SHA, resume_from_runtime_sha256=plan['runtime_sha256'])
        with (root / 'graph-review-stream.log').open('x') as log:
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
            'runtime_sha256': EXPECTED_SHA, 'previous_runtime_sha256': plan['runtime_sha256'],
            'arms': audit, 'eight_after': launch['eight_after'], 'budget_limit_cny': 1000,
            'probe_candidate_imported': False, 'active_graphs_unchanged': True}
    finally:
        if not terminated and alive(pid):
            os.kill(pid, signal.SIGCONT)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--root', type=Path, required=True)
    parser.add_argument('--reviewed-runtime', type=Path, required=True)
    parser.add_argument('--prepare-only', action='store_true')
    parser.add_argument('--timeout-seconds', type=int, default=1800)
    args = parser.parse_args()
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
    staged = root / 'runtime-graph-review-stage'
    archive = root / 'before-graph-review'
    report = root / 'graph-review-deployment.json'
    if archive.exists() or (report.exists() and read(report).get('state') != 'prepared'):
        raise ValueError('prior deployment attempt exists; inspect before proceeding')
    prepare(root, args.reviewed_runtime.resolve(), staged, plan)
    save(report, {'state': 'prepared', 'runtime_sha256': EXPECTED_SHA, 'changes': sorted(FILES)})
    if args.prepare_only:
        return
    deadline = time.monotonic() + args.timeout_seconds
    save(report, {'state': 'waiting_for_safe_window', 'runtime_sha256': EXPECTED_SHA})
    try:
        while time.monotonic() < deadline:
            check_stop(root)
            launch = read(root / 'stream-launch.json')
            result = handover(root, staged, archive, plan, launch, deadline,
                (children, alive, check_stop, recover_evaluation), accounting)
            if result:
                save(report, result)
                return
            time.sleep(5)
        raise TimeoutError('no safe window; original dispatcher retained')
    except Exception as error:
        save(report, {'state': 'failed', 'error': str(error), 'runtime_sha256': EXPECTED_SHA})
        raise


if __name__ == '__main__':
    main()
