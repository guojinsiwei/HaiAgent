"""Selected online ablation streams sharing the existing authorized ledger.

Fresh streams must have empty, separately initialized registries. Resume is explicit
and preserves scored results; the caller must drain retained evaluators beforehand.
"""
from pathlib import Path
from contextlib import closing
import argparse
import concurrent.futures
import copy
import json
import os
import sqlite3
import sys
import threading
import time
import uuid


ARMS = ('full', 'without_local', 'without_task', 'without_collaboration')


def accounting(config):
    """Read-only checks; never create a ledger or clear a pending reservation."""
    path = Path(config['path']).resolve()
    if not path.is_file() or config.get('bucket') != 'ablation':
        raise ValueError('existing ablation ledger required')
    with closing(sqlite3.connect(path.as_uri() + '?mode=ro', uri=True)) as db:
        limits = dict(db.execute('SELECT name,amount FROM limits'))
        if (limits.get('total') != config.get('total_limit_cny', 300)
                or limits.get('bucket:ablation') != config.get('bucket_limit_cny', 300)):
            raise ValueError('ledger limits differ from the authorized ceiling')
        return db.execute('SELECT status,COUNT(*),SUM(charge) FROM calls GROUP BY status').fetchall()


def load_native(root):
    sys.path.insert(0, str(root / 'runtime/ablation/online'))
    import run
    return run


def load_pinned(native, root, budget_limit_cny=300):
    plan = native.read(root / 'plan.json')
    original = native.read(root / 'manifest.json')
    if native.sha(original) != plan['manifest_sha256']:
        raise ValueError('original manifest pin changed')
    manifest_path = root / plan.get('execution_manifest', 'manifest-300.json')
    manifest = native.read(manifest_path) if manifest_path.exists() else original
    declared = plan.get('execution_manifest_sha256')
    if declared is None and (root / 'expansion-launch.json').exists():
        declared = native.read(root / 'expansion-launch.json').get('manifest_sha256')
    if declared is None and manifest != original:
        raise ValueError('expanded manifest requires its original execution pin')
    if declared is not None and native.sha(manifest) != declared:
        raise ValueError('execution manifest pin changed')
    if len(manifest['tasks']) != 300 or manifest.get('per_arm') != 300 or manifest.get('batch_size') != 10:
        raise ValueError('expected 300-task stream with ten-task learning boundaries')
    if [c['after_episode'] for c in manifest['checkpoints']] != list(range(10, 300, 10)):
        raise ValueError('unexpected learning boundaries')
    if manifest['tasks'][:len(original['tasks'])] != original['tasks']:
        raise ValueError('original paired stream prefix differs')
    tasks = manifest['tasks'] + [task for c in manifest['checkpoints']
                               for kind in ('local_sources', 'task_validation') for task in c[kind]]
    if len({task['id'] for task in tasks}) != len(tasks):
        raise ValueError('training/development task overlap')
    if str(native.RUNTIME.resolve()) != plan['runtime']:
        raise ValueError('runtime path changed')
    if native.cli(plan, 'lock')['sha256'] != plan['runtime_sha256']:
        raise ValueError('runtime source pin changed')
    if native.sha(native.read(root / 'base-config.json')) != plan['base_config_sha256']:
        raise ValueError('base config pin changed')
    plan = copy.deepcopy(plan)
    plan['shared_budget'].update(total_limit_cny=budget_limit_cny, bucket_limit_cny=budget_limit_cny)
    accounting(plan['shared_budget'])
    return plan, manifest


def archive_work(path):
    if not path.exists():
        return None
    target = path.parent.parent / 'interrupted-updates' / f'{path.name}-{uuid.uuid4().hex}'
    target.parent.mkdir(parents=True, exist_ok=True)
    path.rename(target)
    return str(target)


def eight_task_schedule(manifest, boundary):
    """Keep the old checkpoints through the handover, then use eight-task windows."""
    if type(boundary) is not int or boundary not in range(0, 300, 10):
        raise ValueError('invalid ten-task handover boundary')
    result = copy.deepcopy(manifest)
    checkpoints = result['checkpoints']
    retained = [c for c in checkpoints if c['after_episode'] <= boundary]
    for ordinal, end in enumerate(range(boundary + 8, 300, 8), len(retained)):
        checkpoint = copy.deepcopy(checkpoints[min(ordinal, len(checkpoints) - 1)])
        checkpoint['after_episode'] = end
        if ordinal >= len(checkpoints):
            for key, seed_base in (('local_sources', 52000), ('task_validation', 62000)):
                for task in checkpoint[key]:
                    seed = seed_base + ordinal
                    task.update(seed=seed, id=f"miniwob-{task['name']}-{seed}")
        retained.append(checkpoint)
    result.update(batch_size=8, checkpoints=retained, ten_task_through=boundary)
    ids = [t['id'] for t in result['tasks']] + [
        t['id'] for c in retained for key in ('local_sources', 'task_validation') for t in c[key]]
    if len(ids) != len(set(ids)):
        raise ValueError('eight-task schedule has overlapping task IDs')
    return result


def require_scored_result(result):
    if result.get('outcome_kind') == 'engineering_failure':
        raise ValueError('engineering_failure cannot enter scored stream; raw attempt retained without GUI replay')
    if (result.get('outcome_kind') == 'resource_limit'
            and result.get('model_requests') == 0
            and result.get('executed_batches') == 0):
        raise ValueError('resource limit before any model request or GUI action; task remains unattempted')
    if result.get('error') or result.get('grading_error') or result.get('official_score') is None:
        raise ValueError('episode incomplete; no automatic GUI replay')
    return result


def adopt_episode(native, root, plan, arm, job, current, out):
    result = require_scored_result(native.read(out / 'result.json'))
    actual = native.read(out / 'run-config.json')
    # Historical runs used both ledger declarations before and after expansion.
    # Accept only exact known configurations, with identical ledger/path/task/mask.
    variants = []
    for ceiling in dict.fromkeys((100, 300, plan['shared_budget']['total_limit_cny'])):
        oldplan = copy.deepcopy(plan)
        oldplan['shared_budget'].update(total_limit_cny=ceiling, bucket_limit_cny=ceiling)
        base = native.original_base_config(root, oldplan, arm, current['config'], job['id'], True)
        previous = plan.get('resume_from_runtime_sha256')
        compatible = [base]
        if previous:
            compatible.append(dict(base, collaboration_source_sha256=previous))
        for config in compatible:
            variants.extend([config, dict(config, transport_recoveries=1, bounded_response_recovery=True)])
    if actual not in variants:
        raise ValueError('existing episode configuration differs from approved pinned configuration')
    snapshot = native.read(out / 'batch-source.json')
    if snapshot['taskId'] != job['id'] or snapshot.get('collaborationEvolution') != current['config']:
        raise ValueError('existing episode task or version differs')
    if not snapshot.get('halted') or not any(event.get('type') == 'halt' and
            event.get('reason') == snapshot['halted'] for event in snapshot.get('events', [])):
        raise ValueError('existing episode source is not sealed')
    native.save(out / 'stream-adoption.json', {'rerun': False, 'time': time.time()})
    return result


def run_arm(native, root, plan, manifest, arm, resume=False):
    from python.runtime import RunStop
    armroot = root / 'arms' / arm
    status_file = armroot / 'status.json'
    if status_file.exists() and not resume:
        raise ValueError('fresh stream already has results; explicit resume required')
    state = native.read(status_file) if status_file.exists() else {'arm': arm, 'results': [], 'updates': []}
    current = native.cli(plan, 'runtime-config', '--registry', str(armroot / 'registry'), '--mode', 'enforce')
    initial = native.read(armroot / 'initial.json')
    if not resume and (current != initial or current['config']['experiences'] or state['results'] or state['updates']):
        raise ValueError('fresh arm requires an empty independently initialized registry')
    state.pop('error', None)
    target=len(manifest['tasks'])
    workers=plan.get('episode_workers_per_arm',2)
    state.update(status='running', scheduler='stream_runner.py', target_per_arm=target, episode_workers=workers)
    native.save(status_file, state)
    halt = threading.Event()
    checkpoints = {c['after_episode']: c for c in manifest['checkpoints']}

    def record_update(start, end):
        nonlocal current
        work = armroot / 'updates' / str(end)
        batch = [r for r in state['results'] if start < r['index'] <= end]
        pinned = {r['version'] for r in batch}
        if len(pinned) != 1:
            raise ValueError('learning batch contains mixed registry versions')
        before = next(iter(pinned))
        summary_file = work / 'summary.json'
        if summary_file.exists():
            update = native.read(summary_file)
            if update.get('before_version') != before or update.get('after_version') != current['registry_version_id']:
                raise ValueError('uncommitted learning summary does not match active version')
        else:
            if current['registry_version_id'] != before:
                raise ValueError('active graph changed without a committed summary; evaluator must be drained')
            if work.exists():
                archive_work(work)
            sources = [armroot / 'episodes' / f'{i:03d}' / 'batch-source.json' for i in range(start+1, end+1)]
            learning_manifest = manifest
            if end - start == 8:
                domains = {task['domain'] for task in manifest['tasks'][start:end]}
                learning_manifest = dict(manifest, evolution_plan=dict(manifest['evolution_plan'],
                    min_distinct_training_tasks=8,
                    min_domains=min(manifest['evolution_plan']['min_domains'], len(domains))))
            for attempt in range(2):
                native.check_stop(root)
                try:
                    update = native.evolve(root, plan, learning_manifest, arm, checkpoints[end], current, sources)
                    break
                except RunStop as error:
                    transient = any(word in str(error).lower() for word in ('transport', 'network'))
                    if not transient:
                        raise
                    if attempt == 0:
                        archive_work(work)
                        continue
                    update = {'before_version': before, 'after_version': before, 'published': False,
                              'workflow_changed': False, 'learning': {'status': 'engineering_error'},
                              'evaluation': {'status': 'engineering_error', 'reason': str(error)[-1000:]}}
                    native.save(summary_file, update)
                    break
                except ValueError as error:
                    if str(error) != 'source has no supplied accepted event':
                        raise
                    update = {'before_version': before, 'after_version': before, 'published': False,
                              'workflow_changed': False, 'learning': {'status': 'insufficient_evidence',
                              'reason': str(error)}, 'evaluation': {'status': 'not_started'}}
                    native.save(summary_file, update)
                    break
        update = dict(update, after_episode=end)
        state['updates'].append(update)
        current = native.cli(plan, 'runtime-config', '--registry', str(armroot / 'registry'), '--mode', 'enforce')
        native.save(status_file, state)

    def execute(index, pinned):
        if halt.is_set():
            raise RuntimeError('arm cancelled after another episode failed')
        try:
            native.check_stop(root)
            out = armroot / 'episodes' / f'{index:03d}'
            job = manifest['tasks'][index-1]
            if out.exists():
                if not resume:
                    raise ValueError('fresh stream contains an existing episode')
                return adopt_episode(native, root, plan, arm, job, pinned, out)
            return require_scored_result(native.episode(root, plan, arm, job, pinned, out))
        except BaseException:
            # Signal inside the worker before its slot can take another queued
            # task; a provider/config failure must not consume the whole batch.
            halt.set()
            raise

    try:
        results = state['results']
        indices = [r['index'] for r in results]
        if len(indices) != len(set(indices)) or any(not 1 <= i <= target for i in indices):
            raise ValueError('duplicate or out-of-range scored task')
        if any(r['task_id'] != manifest['tasks'][r['index']-1]['id'] for r in results):
            raise ValueError('existing scored task differs from manifest')
        recorded = [u.get('after_episode', (i+1)*10) for i, u in enumerate(state['updates'])]
        ends = list(checkpoints)
        if recorded != ends[:len(recorded)]:
            raise ValueError('learning summaries are not a contiguous prefix')
        with concurrent.futures.ThreadPoolExecutor(max_workers=workers) as pool:
            for start, end in zip([0, *ends], [*ends, target]):
                done = {r['index'] for r in state['results']}
                if not set(range(1, start+1)).issubset(done):
                    raise ValueError('earlier scored tasks missing')
                pending = {pool.submit(execute, i, current): i
                           for i in range(start+1, end+1) if i not in done}
                try:
                    for future in concurrent.futures.as_completed(pending):
                        i = pending[future]
                        result = future.result()
                        state['results'].append({'index': i, 'task_id': manifest['tasks'][i-1]['id'],
                            'official_score': result['official_score'], 'version': current['registry_version_id'],
                            'policy_id': current['config']['version_id'],
                            'result_file': str(armroot / 'episodes' / f'{i:03d}' / 'result.json')})
                        state['results'].sort(key=lambda r: r['index'])
                        native.save(status_file, state)
                except BaseException:
                    halt.set()
                    for future in pending:
                        future.cancel()
                    raise
                if end in checkpoints and end not in recorded:
                    if any(r['index'] > end for r in state['results']):
                        raise ValueError('later scores exist before an uncommitted learning boundary')
                    record_update(start, end)
                    recorded.append(end)
        state['status'] = 'completed'
    except BaseException as error:
        state.update(status='stopped', error=str(error)[-1500:])
        native.save(armroot / 'stream-error.json', {'error': state['error'], 'time': time.time()})
    finally:
        native.save(status_file, state)
    return {'arm': arm, 'status': state['status'], 'completed': len(state['results'])}


def main(root, arms, resume=False, eight_after=None, budget_limit_cny=300):
    if not arms or len(arms) != len(set(arms)) or any(arm not in ARMS for arm in arms):
        raise ValueError('explicit distinct arm selection required')
    native = load_native(root)
    plan, manifest = load_pinned(native, root, budget_limit_cny)
    native.check_stop(root)
    if eight_after is not None and (not resume or len(eight_after) != len(arms)):
        raise ValueError('provide one eight-task handover boundary per resumed arm')
    schedules = ({arm: eight_task_schedule(manifest, boundary) for arm, boundary in zip(arms, eight_after)}
                 if eight_after is not None else dict.fromkeys(arms, manifest))
    lock = root / 'stream-runner.lock'
    with lock.open('x', encoding='utf-8') as file:
        file.write(json.dumps({'pid': os.getpid(), 'arms': arms, 'time': time.time()}))
    try:
        sys.path[:0] = [str(Path(plan['assets']) / 'deps'), plan['osworld']]
        native.original_base_config = native.base_config
        def recovery_config(*args, **kwargs):
            cfg = native.original_base_config(*args, **kwargs)
            return dict(cfg, transport_recoveries=1, bounded_response_recovery=True)
        native.base_config = recovery_config
        native.save(root / 'stream-launch.json', {'pid': os.getpid(), 'arms': arms, 'time': time.time(),
            'resume': resume, 'workers_per_arm': 2, 'runtime_sha256': plan['runtime_sha256'],
            'manifest_sha256': native.sha(manifest), 'shared_budget': plan['shared_budget'],
            'eight_after': dict(zip(arms, eight_after)) if eight_after is not None else None,
            'arm_schedule_sha256': {arm: native.sha(value) for arm, value in schedules.items()}})
        with concurrent.futures.ThreadPoolExecutor(max_workers=len(arms)) as pool:
            futures = {pool.submit(run_arm, native, root, plan, schedules[arm], arm, resume): arm for arm in arms}
            results = []
            for future in concurrent.futures.as_completed(futures):
                arm = futures[future]
                try:
                    results.append(future.result())
                except BaseException as error:
                    native.save(root / 'arms' / arm / 'stream-error.json', {'error': str(error)[-1500:]})
                    results.append({'arm': arm, 'status': 'stopped', 'error': str(error)[-1500:]})
        native.save(root / 'stream-completion.json', {'time': time.time(), 'arms': results,
            'budget': accounting(plan['shared_budget'])})
    finally:
        lock.unlink()


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('root', type=Path)
    parser.add_argument('--arms', nargs='+', choices=ARMS, required=True)
    parser.add_argument('--resume', action='store_true')
    parser.add_argument('--eight-after', nargs='+', type=int)
    parser.add_argument('--budget-limit-cny', type=int, default=300)
    args = parser.parse_args()
    if args.budget_limit_cny <= 0:
        parser.error('--budget-limit-cny must be positive')
    main(args.root.resolve(), args.arms, args.resume, args.eight_after, args.budget_limit_cny)
