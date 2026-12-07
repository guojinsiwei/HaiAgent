"""Resume one drained OSWorld arm using the experiment's pinned runtime."""

import argparse
import hashlib
import json
from concurrent.futures import ThreadPoolExecutor, as_completed
from contextlib import closing
import os
import signal
from pathlib import Path
import sqlite3
import subprocess
import sys
from threading import Event
import time
import uuid
import math


ROOT = Path('/data/share/lizh639/jz-live-validation-20261104/osworld-cpu-200-20261106')
LEDGER = ROOT.parent / 'osworld-online-100-20261106' / 'budget.sqlite'
ARMS = ('full', 'without_local', 'without_task', 'without_collaboration')
PINS = {
    'runtime_sha256': '8712e52507f449c696a4e43474fb292ef953e616624e03c5c55ce4f41aa64494',
    'base_config_sha256': '5fa60e73508b3f6cd45f542bd33de1843d89fe84d620f471df2550cdfb7ba8db',
    'manifest_sha256': 'd203a7e4bb7a4699cc72d8c62962ae9e44a300e3dc02fc7b296d7fb70fa3eb92',
}
LOCAL_DENIAL = 'all-role budget cannot reserve next request'
SHARED_DENIAL = 'Shared experiment or cumulative task budget cannot reserve next request'
MAXIMUM_CAP = 5000
WORKER_TIMEOUT = 2100
STARTUP_ERRORS = (
    'Chrome DevTools websocket server not ready',
    'desktop startup did not reach a nonblack stable frame',
)


def budget_stop(result):
    reasons = (result.get('agent_status'), result.get('error'))
    for kind, message in (('shared', SHARED_DENIAL), ('local', LOCAL_DENIAL)):
        if any(reason in (message, 'RunStop: ' + message) for reason in reasons):
            return kind
    return None


def refresh_budget(plan):
    with closing(sqlite3.connect(LEDGER.as_uri() + '?mode=ro', uri=True, timeout=30)) as db:
        limits = dict(db.execute('SELECT name, amount FROM limits'))
    cap = limits.get('total')
    if type(cap) not in (int, float) or not 1000 <= cap <= MAXIMUM_CAP or cap != limits.get('bucket:osworld_ablation'):
        raise ValueError('shared ledger outside authorized range')
    return dict(plan, shared_budget=dict(plan['shared_budget'], total_limit_cny=cap, bucket_limit_cny=cap))


def skip_attempt(native, out, job, kind, reason):
    """Annotate the preserved attempt; never replace a worker's result."""
    out.mkdir(parents=True, exist_ok=True)
    marker = out / 'maintenance-skip.json'
    if not marker.exists():
        native.save(marker, {'task_id': job['id'], 'skip_kind': kind, 'reason': reason,
                            'time': time.time(), 'scored': False, 'rerun': False,
                            'raw_attempt': str(out), 'worker_log': str(out.with_suffix('.log')),
                            'files': sorted(str(p.relative_to(out)) for p in out.rglob('*') if p.is_file())})
    saved = native.read(marker)
    return {'task_id': job['id'], '_skip_kind': saved['skip_kind'], '_skip_reason': saved['reason']}


def load_plan(native):
    plan = native.read(ROOT / 'plan.json')
    manifest = native.read(ROOT / 'manifest.json')
    base = native.read(ROOT / 'base-config.json')
    budget = plan['shared_budget']
    if (
        any(plan.get(key) != value for key, value in PINS.items())
        or native.sha(manifest) != PINS['manifest_sha256']
        or native.sha(base) != PINS['base_config_sha256']
        or Path(plan['runtime']).resolve() != native.RUNTIME.resolve()
        or native.cli(plan, 'lock')['sha256'] != PINS['runtime_sha256']
        or plan['episode_workers_per_arm'] != 2
        or manifest['per_arm'] != 200
        or len(manifest['tasks']) != 200
        or budget['bucket'] != 'osworld_ablation'
        or Path(budget['path']).resolve() != LEDGER.resolve()
    ):
        raise ValueError('OSWorld experiment pins differ')
    with closing(sqlite3.connect(LEDGER.as_uri() + '?mode=ro', uri=True, timeout=30)) as db:
        limits = dict(db.execute('SELECT name, amount FROM limits'))
    ceiling = limits.get('total')
    if not (
        isinstance(ceiling, (int, float))
        and 1000 <= ceiling <= MAXIMUM_CAP
        and ceiling == limits.get('bucket:osworld_ablation')
    ):
        raise ValueError('OSWorld ledger ceiling outside authorized overnight range')
    auth = native.read(ROOT / 'authorization.json')
    if auth['gpu'] is not False or auth['budget_cny'] != 1000:
        raise ValueError('unexpected original OSWorld authorization')
    if not os.environ.get(base['api_key_env']):
        raise ValueError('authorized credential wrapper is missing')
    plan['shared_budget'] = dict(budget, total_limit_cny=ceiling, bucket_limit_cny=ceiling)
    sys.path[:0] = [str(Path(plan['assets']) / 'deps'), plan['osworld']]
    return plan, manifest


def running_pid(pid):
    try:
        stat = (Path('/proc') / str(int(pid)) / 'stat').read_text()
    except (FileNotFoundError, ProcessLookupError):
        return False
    return stat.rsplit(')', 1)[1].split()[0] != 'Z'


def assert_drained(native, arm, state, armroot):
    if state['status'] not in ('stopped', 'running'):
        raise ValueError('arm is neither stopped nor orphan-running')
    if state['status'] == 'running':
        for name in ('stream-launch.json', 'boot-recovery-launch.json'):
            if running_pid(native.read(ROOT / name)['pid']):
                raise ValueError('original launch parent is still running')
        prior = armroot / 'overnight-runner-launch.json'
        if prior.exists() and running_pid(native.read(prior)['pid']):
            raise ValueError('previous overnight parent is still running')
    prefixes = tuple(str(armroot / name) + '/' for name in ('episodes', 'updates'))
    for path in Path('/proc').glob('[0-9]*/cmdline'):
        try:
            args = path.read_bytes().decode(errors='replace').split('\0')
        except (FileNotFoundError, ProcessLookupError, PermissionError):
            continue
        if any(arg.startswith(prefixes) for arg in args):
            raise ValueError(f'{arm} still has an episode or validation process')


def validate_config(native, root, plan, arm, job, current, out):
    actual = native.read(out / 'run-config.json')
    ceiling = actual.get('shared_budget', {}).get('total_limit_cny')
    if type(ceiling) not in (int, float) or not (
        ceiling in (100, 300) or 1000 <= ceiling <= plan['shared_budget']['total_limit_cny']
    ):
        raise ValueError('existing episode used an unknown budget declaration')
    historical = dict(plan, shared_budget=dict(
        plan['shared_budget'], total_limit_cny=ceiling, bucket_limit_cny=ceiling))
    expected = native.original_base_config(root, historical, arm, current['config'], job['id'], True)
    bounded = dict(expected, transport_recoveries=1, bounded_response_recovery=True)
    if actual not in (expected, bounded):
        raise ValueError('existing episode configuration differs from the pinned configuration')
    return ceiling


def existing_result(native, root, plan, arm, job, current, out, *, adopt=False):
    ceiling = validate_config(native, root, plan, arm, job, current, out)
    result = native.read(out / 'result.json')
    if result.get('task_id') != job['id']:
        raise ValueError('existing episode result differs from the pinned task')
    denial = budget_stop(result)
    if denial == 'shared':
        if adopt and ceiling < plan['shared_budget']['total_limit_cny']:
            return dict(result, _historical_shared_denial=True)
        raise RuntimeError(SHARED_DENIAL)
    if denial == 'local':
        return result
    result = require_scored_result(result)
    try:
        snapshot = native.read(out / 'batch-source.json')
    except (ValueError, OSError):
        snapshot = {}
    if (
        snapshot.get('taskId') != job['id']
        or snapshot.get('collaborationEvolution') != current['config']
        or not snapshot.get('halted')
        or not any(event.get('type') == 'halt' and event.get('reason') == snapshot['halted']
                   for event in snapshot.get('events', []))
    ):
        # A valid official grade remains a grade even when post-task sealing
        # failed. Preserve it, prohibit replay, and exclude it from learning.
        return dict(result, _learning_eligible=False,
                    _trajectory_issue='missing or inconsistent sealed learning source')
    return result


def safe_startup_failure(native, out):
    result_file = out / 'result.json'
    if not result_file.is_file():
        return False
    result = native.read(result_file)
    return (
        result.get('outcome_kind') == 'engineering_failure'
        and result.get('phase') == 'setup'
        and result.get('official_score') is None
        and result.get('model_requests') == 0
        and result.get('executed_batches') == 0
        and any(reason in (result.get('error') or '') for reason in STARTUP_ERRORS)
        and not any((out / name).exists() for name in (
            'cost-ledger.jsonl', 'model-responses.jsonl', 'batch-source.json'))
    )


def archive_startup(native, out):
    archive = out.parent / 'startup-retries' / f'{out.name}-{uuid.uuid4().hex}'
    archive.parent.mkdir(exist_ok=True)
    out.rename(archive)
    log = out.with_suffix('.log')
    if log.exists():
        log.rename(archive / 'worker.log')
    native.save(archive / 'recovery.json', {'reason': 'zero-call, zero-action startup failure',
                                           'scored': False, 'time': time.time()})


def prepare_pending(native, recovery, root, plan, arm, job, current, out):
    if not out.exists():
        if out.with_suffix('.log').exists() and out.with_suffix('.log').stat().st_size:
            return skip_attempt(native, out, job, 'incomplete_attempt', 'orphaned worker log; no replay')
        return None
    if (out / 'maintenance-skip.json').exists():
        saved = native.read(out / 'maintenance-skip.json')
        return skip_attempt(native, out, job, saved['skip_kind'], saved['reason'])
    validate_config(native, root, plan, arm, job, current, out)
    worker_log = out.with_suffix('.log')
    if (worker_log.exists() and 'Existing budget limit cannot be silently changed' in worker_log.read_text(errors='replace')
            and not any((out / n).exists() for n in ('cost-ledger.jsonl', 'model-responses.jsonl', 'agent.jsonl'))):
        archive = out.parent / 'budget-transition' / f'{out.name}-{uuid.uuid4().hex}'
        archive.parent.mkdir(exist_ok=True)
        out.rename(archive)
        worker_log.rename(archive / 'worker.log')
        native.save(archive / 'recovery.json', {'reason': 'budget ceiling changed before first model call',
                                               'scored': False, 'time': time.time()})
        return None
    if recovery.safe_boot_failure(out):
        recovery.archive_boot(out)
        return None
    if safe_startup_failure(native, out):
        archive_startup(native, out)
        return None
    if not (out / 'result.json').exists():
        return skip_attempt(native, out, job, 'incomplete_attempt', 'partial attempt preserved without replay')
    result = existing_result(native, root, plan, arm, job, current, out, adopt=True)
    if not budget_stop(result) and not result.get('_skip_kind'):
        native.save(out / 'stream-adoption.json', {'rerun': False, 'time': time.time()})
    return result


def run_episode(native, recovery, root, plan, arm, job, current, out):
    native.check_stop(root)
    plan = refresh_budget(plan)
    with closing(sqlite3.connect(LEDGER.as_uri() + '?mode=ro', uri=True, timeout=30)) as db:
        occupied = db.execute('SELECT COALESCE(SUM(charge),0) FROM calls').fetchone()[0]
    if plan['shared_budget']['total_limit_cny'] - occupied < 1.1670016:
        raise RuntimeError(SHARED_DENIAL)
    config = out.with_suffix('.config.json')
    task = out.with_suffix('.task.json')
    log = out.with_suffix('.log')
    native.save(config, native.base_config(root, plan, arm, current['config'], job['id'], True))
    native.save(task, job)
    for attempt in range(2):
        with log.open('w', encoding='utf-8') as output:
            process = subprocess.Popen([plan['python'], str(Path(__file__).resolve()), 'worker',
                                        str(config), str(task), str(out), plan['node']],
                                       env=native.env_settings(plan), stdout=output,
                                       stderr=subprocess.STDOUT, start_new_session=True)
            timed_out = False
            try:
                process.wait(timeout=WORKER_TIMEOUT)
            except subprocess.TimeoutExpired:
                timed_out = True
                # SIGTERM raises in our Python worker so its existing finally
                # blocks close the environment; no other task process is signalled.
                process.terminate()
                try:
                    process.wait(timeout=90)
                except subprocess.TimeoutExpired:
                    os.killpg(process.pid, signal.SIGKILL)
                    process.wait()
        native.check_stop(root)
        if timed_out:
            return skip_attempt(native, out, job, 'engineering_timeout', 'worker exceeded 2100s; raw attempt retained')
        result_file = out / 'result.json'
        raw = native.read(result_file) if result_file.is_file() else {}
        if process.returncode == 0 or (raw and (budget_stop(raw) or
                raw.get('phase') == 'graded' and raw.get('error') is None and not raw.get('grading_error'))):
            return existing_result(native, root, refresh_budget(plan), arm, job, current, out, adopt=True)
        if attempt == 0 and recovery.safe_boot_failure(out):
            recovery.archive_boot(out)
        elif attempt == 0 and safe_startup_failure(native, out):
            archive_startup(native, out)
        elif (attempt == 0 and 'Existing budget limit cannot be silently changed' in log.read_text(errors='replace')
              and not any((out / n).exists() for n in ('cost-ledger.jsonl', 'model-responses.jsonl', 'agent.jsonl'))):
            archive = out.parent / 'budget-transition' / f'{out.name}-{uuid.uuid4().hex}'
            archive.parent.mkdir(exist_ok=True)
            out.rename(archive)
            log.rename(archive / 'worker.log')
            native.save(archive / 'recovery.json', {'reason': 'budget ceiling changed before first model call',
                                                   'scored': False, 'time': time.time()})
            plan = refresh_budget(plan)
            native.save(config, native.base_config(root, plan, arm, current['config'], job['id'], True))
        else:
            return skip_attempt(native, out, job, 'engineering_failure',
                                f'worker exit {process.returncode} after bounded startup recovery; raw attempt retained')
        time.sleep(3)
        native.check_stop(root)


def require_scored_result(result):
    if result.get('outcome_kind') == 'engineering_failure':
        raise ValueError('engineering failure cannot enter scored stream; raw attempt preserved')
    score = result.get('official_score')
    if (result.get('error') or result.get('grading_error') or result.get('phase') != 'graded'
            or type(score) not in (int, float) or not math.isfinite(score)):
        raise ValueError('episode incomplete; raw attempt preserved')
    return result


def record_result(native, state, status_file, current, job, out, index, result):
    row = {'index': index, 'task_id': job['id'], 'version': current['registry_version_id'],
           'policy_id': current['config']['version_id'], 'result_file': str(out / 'result.json')}
    denial = budget_stop(result)
    if result.get('_skip_kind') or denial:
        if denial == 'shared' and result.get('_historical_shared_denial') is not True:
            raise RuntimeError(SHARED_DENIAL)
        row['reason'] = result.get('_skip_reason') or (LOCAL_DENIAL if denial == 'local' else SHARED_DENIAL)
        row['skip_kind'] = result.get('_skip_kind') or ('local_budget' if denial == 'local' else 'shared_budget')
        if not (out / 'maintenance-skip.json').exists():
            skip_attempt(native, out, job, row['skip_kind'], row['reason'])
        row['skip_file'] = str(out / 'maintenance-skip.json')
        row['time'] = time.time()
        records = state['skips']
    else:
        row['official_score'] = require_scored_result(result)['official_score']
        row['learning_eligible'] = result.get('_learning_eligible', True)
        if result.get('_trajectory_issue'):
            row['trajectory_issue'] = result['_trajectory_issue']
            native.save(out / 'maintenance-trajectory-issue.json', {
                'time': time.time(), 'reason': result['_trajectory_issue'],
                'official_score_retained': True, 'learning_eligible': False, 'rerun': False})
        records = state['results']
    if any(r['index'] == index for r in [*state['results'], *state['skips']]):
        raise ValueError('task outcome already recorded; refusing duplicate')
    records.append(row)
    records.sort(key=lambda item: item['index'])
    native.save(status_file, state)


def incomplete_learning(native, plan, armroot, current, before, work, reason):
    # runtime-config enforces the registry's published version. Do not promote
    # a candidate merely to recover a partially written learning summary.
    active = native.cli(plan, 'runtime-config', '--registry', str(armroot / 'registry'), '--mode', 'enforce')
    after = active['registry_version_id']
    update = {'before_version': before, 'after_version': after,
              'published': after != before,
              'workflow_changed': active['config'].get('workflow') != current['config'].get('workflow'),
              'recovered_existing_activation': after != before,
              'registry_evidence': str(armroot / 'registry' / 'experience-store.json'),
              'learning': {'status': 'skipped_engineering', 'reason': reason,
                           'raw_artifacts': str(work), 'rerun': False},
              'evaluation': {'status': 'incomplete', 'reason': reason}}
    if (work / 'summary.json').exists():
        # Retain even inconsistent prior summaries as evidence.
        (work / 'summary.json').rename(work / f'summary-before-recovery-{uuid.uuid4().hex}.json')
    native.save(work / 'maintenance-skip.json', {'time': time.time(), 'reason': reason,
                                              'raw_artifacts': str(work), 'new_publication': False})
    native.save(work / 'summary.json', update)
    return update


def learning_update(native, stream, root, plan, manifest, arm, armroot, current, state, checkpoint, start):
    end = checkpoint['after_episode']
    work = armroot / 'updates' / str(end)
    summary = work / 'summary.json'
    all_scored = [row for row in state['results'] if start < row['index'] <= end]
    batch = [row for row in all_scored if row.get('learning_eligible', True)]
    skipped = [row for row in state['skips'] if start < row['index'] <= end]
    versions = {row['version'] for row in [*all_scored, *skipped]}
    if len(versions) != 1:
        raise ValueError('learning window has inconsistent registry versions')
    before = next(iter(versions))
    plan = refresh_budget(plan)
    if summary.exists():
        try:
            update = native.read(summary)
        except (ValueError, OSError):
            return incomplete_learning(native, plan, armroot, current, before, work,
                                       'incomplete learning summary retained for analysis')
        if update.get('before_version') == before and update.get('after_version') == current['registry_version_id']:
            return update
        return incomplete_learning(native, plan, armroot, current, before, work,
                                   'partial learning summary does not match current registry; artifacts retained')
    if work.exists() and any(work.iterdir()):
        return incomplete_learning(native, plan, armroot, current, before, work,
                                   'interrupted learning or evaluation; retained without replay')
    if current['registry_version_id'] != before:
        return incomplete_learning(native, plan, armroot, current, before, work,
                                   'previously published registry activation recovered without complete summary')
    if work.exists():
        stream.archive_work(work)
    if len(batch) < manifest['evolution_plan']['min_distinct_training_tasks'] or len(batch) != end - start:
        update = {'before_version': before, 'after_version': before, 'published': False,
                  'workflow_changed': False, 'learning': {'status': 'insufficient_evidence',
                  'reason': 'incomplete training window; continue with validated current graph',
                  'scored': len(batch), 'skipped': len(skipped)},
                  'evaluation': {'status': 'not_started'}}
        native.save(summary, update)
        return update
    sources = [armroot / 'episodes' / f"{row['index']:03d}" / 'batch-source.json' for row in batch]
    native.check_stop(root)
    try:
        return native.evolve(root, plan, manifest, arm, checkpoint, current, sources)
    except Exception as error:
        native.check_stop(root)
        return incomplete_learning(native, plan, armroot, current, before, work,
                                   type(error).__name__ + ': ' + str(error)[-1000:])


def run_arm(native, stream, recovery, root, plan, manifest, arm, state):
    armroot = root / 'arms' / arm
    status_file = armroot / 'status.json'
    state.setdefault('skips', [])
    tasks = manifest['tasks']
    target = len(tasks)
    checkpoints = {point['after_episode']: point for point in manifest['checkpoints']}
    boundaries = list(checkpoints)
    recorded = [update['after_episode'] for update in state['updates']]
    if recorded != boundaries[:len(recorded)]:
        raise ValueError('learning summaries are not a contiguous prefix')
    rows = [*state['results'], *state['skips']]
    done = {row['index'] for row in rows}
    if len(done) != len(rows) or any(
        not 1 <= row['index'] <= target or row['task_id'] != tasks[row['index'] - 1]['id'] for row in rows
    ):
        raise ValueError('existing scored or skipped tasks differ from the pinned manifest')
    current = native.cli(plan, 'runtime-config', '--registry', str(armroot / 'registry'), '--mode', 'enforce')
    state.pop('error', None)
    state.update(status='running', scheduler=Path(__file__).name, target_per_arm=target, episode_workers=2)
    native.save(status_file, state)
    halt = Event()

    def execute(index, pinned):
        if halt.is_set():
            raise RuntimeError('arm stopped after another worker failed')
        try:
            return run_episode(native, recovery, root, plan, arm, tasks[index - 1],
                               pinned, armroot / 'episodes' / f'{index:03d}')
        except Exception as error:
            native.check_stop(root)
            if SHARED_DENIAL in str(error):
                halt.set()
                raise
            return skip_attempt(native, armroot / 'episodes' / f'{index:03d}', tasks[index - 1],
                                'engineering_failure', type(error).__name__ + ': ' + str(error)[-1000:])

    try:
        with ThreadPoolExecutor(max_workers=2) as pool:
            for start, end in zip([0, *boundaries], [*boundaries, target]):
                native.check_stop(root)
                if not set(range(1, start + 1)).issubset(done):
                    raise ValueError('earlier scored or skipped tasks are missing')
                if end in recorded:
                    if not set(range(start + 1, end + 1)).issubset(done):
                        raise ValueError('committed learning boundary is missing task outcomes')
                    continue
                if any(index > end for index in done):
                    raise ValueError('later outcomes exist before an uncommitted learning boundary')
                pending = []
                for index in range(start + 1, end + 1):
                    if index in done:
                        continue
                    out = armroot / 'episodes' / f'{index:03d}'
                    try:
                        result = prepare_pending(native, recovery, root, refresh_budget(plan), arm, tasks[index - 1], current, out)
                    except Exception as error:
                        native.check_stop(root)
                        if SHARED_DENIAL in str(error):
                            raise
                        result = skip_attempt(native, out, tasks[index - 1], 'invalid_or_incomplete_attempt',
                                              type(error).__name__ + ': ' + str(error)[-1000:])
                    if result is None:
                        pending.append(index)
                    else:
                        record_result(native, state, status_file, current, tasks[index - 1], out, index, result)
                        done.add(index)
                futures = {pool.submit(execute, index, current): index for index in pending}
                try:
                    for future in as_completed(futures):
                        index = futures[future]
                        result = future.result()
                        out = armroot / 'episodes' / f'{index:03d}'
                        record_result(native, state, status_file, current, tasks[index - 1], out, index, result)
                        done.add(index)
                except BaseException:
                    halt.set()
                    for future in futures:
                        future.cancel()
                    raise
                if end in checkpoints:
                    update = learning_update(native, stream, root, plan, manifest, arm, armroot,
                                             current, state, checkpoints[end], start)
                    state['updates'].append(dict(update, after_episode=end))
                    current = native.cli(plan, 'runtime-config', '--registry', str(armroot / 'registry'),
                                         '--mode', 'enforce')
                    native.save(status_file, state)
        state['status'] = 'completed'
    except BaseException as error:
        state.update(status='stopped', error=str(error)[-1500:])
        native.save(armroot / 'stream-error.json', {'error': state['error'], 'time': time.time()})
        raise
    finally:
        native.save(status_file, state)


def main():
    sys.path.insert(0, str(ROOT))
    import recover_boot
    import stream_runner

    native = stream_runner.load_native(ROOT)

    import fcntl

    if len(sys.argv) > 1 and sys.argv[1] == 'worker':
        def terminate_worker(signum, frame):
            raise TimeoutError('maintenance worker deadline; close this task environment')
        signal.signal(signal.SIGTERM, terminate_worker)
        try:
            native.worker(*sys.argv[2:])
        finally:
            out = Path(sys.argv[4])
            if out.is_dir():
                native.save(out / 'maintenance-execution.json', {
                    'wrapper_sha256': hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
                    'worker_deadline_seconds': WORKER_TIMEOUT, 'time': time.time(),
                    'pinned_runtime_modified': False})
        return

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('arm', choices=ARMS)
    arm = parser.parse_args().arm
    armroot = ROOT / 'arms' / arm
    native.check_stop(ROOT)
    with (armroot / 'recovery.lock').open('r+') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        native.check_stop(ROOT)
        state = native.read(armroot / 'status.json')
        assert_drained(native, arm, state, armroot)
        plan, manifest = load_plan(native)
        native.original_base_config = native.base_config

        def bounded_config(*args, **kwargs):
            return dict(native.original_base_config(*args, **kwargs),
                        transport_recoveries=1, bounded_response_recovery=True)

        native.base_config = bounded_config
        native.save(armroot / 'overnight-runner-launch.json', {
            'pid': os.getpid(), 'arm': arm, 'started': time.time(),
            'shared_budget': plan['shared_budget'], 'runtime_sha256': plan['runtime_sha256'],
            'wrapper_sha256': hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
        })
        run_arm(native, stream_runner, recover_boot, ROOT, plan, manifest, arm, state)


if __name__ == '__main__':
    main()
