"""Migrate live ablation streams after their old workers drain."""
import argparse
import json
import os
from pathlib import Path
import shutil
import signal
import sqlite3
import subprocess
import sys
import time

from deploy_online import cli, read, save, WRAPPER, pending_ready

BASE = Path(__file__).resolve().parent.parent
MINI = BASE / 'miniwob-restart-20261106'
CONTROL = BASE / 'miniwob-online-20261105'
OSWORLD = BASE / 'osworld-online-100-20261106'
sys.path.insert(0, str(MINI))
from switch_to_eight import alive, check_stop, children, recover_evaluation

KNOWN_OSWORLD_FAILURES = (
    'Chrome DevTools websocket server not ready',
    'desktop startup did not reach a nonblack stable frame',
)


def startup_failure(out):
    result_file = out / 'result.json'
    if not result_file.is_file():
        return False
    result = read(result_file)
    return (result.get('official_score') is None
            and result.get('outcome_kind') == 'engineering_failure'
            and result.get('model_requests') == result.get('executed_batches') == 0
            and any(reason in str(result.get('error')) for reason in KNOWN_OSWORLD_FAILURES)
            and not any((out / f).exists() for f in ('cost-ledger.jsonl', 'model-responses.jsonl')))


def unfinished(root, launch):
    result = []
    for arm in launch['arms']:
        directory = root / 'arms' / arm
        status = read(directory / 'status.json')
        if status['status'] == 'stopped':
            if (root == MINI and arm == 'full' and len(status['results']) == 100
                    and status.get('error') == 'all-role budget cannot reserve next request'
                    and read(directory / 'updates/100/learning/status.json')['status'] == 'interrupted'):
                continue
            if root == OSWORLD and arm == 'without_local' and startup_failure(directory / 'updates/8/local-source-1'):
                continue
            if root == OSWORLD and arm == 'without_collaboration' and startup_failure(directory / 'episodes/009'):
                continue
            raise ValueError(f'unreviewed stop: {arm}: {status.get("error")}')
        if status['status'] not in ('running', 'completed'):
            raise ValueError(f'cannot migrate arm in {status["status"]} state: {arm}')
        result += [(directory, work) for work in (directory / 'updates').iterdir()
                   if work.name.isdecimal() and not (work / 'summary.json').exists()]
    return result


def ready(root, launch):
    commands = []
    for pid in children(launch['pid']):
        try:
            commands.append((Path('/proc') / str(pid) / 'cmdline').read_bytes().split(b'\0'))
        except FileNotFoundError:
            continue
    evaluator = os.fsencode(root / 'runtime/ablation/online/evaluate.mjs')
    return pending_ready([work for _, work in unfinished(root, launch)], commands, evaluator)


def drain_episodes(root, plan, launch, manifest):
    snapshots = {}
    retry = []
    for arm in launch['arms']:
        directory = root / 'arms' / arm
        status = read(directory / 'status.json')
        scores = status['results']
        indices = {row['index'] for row in scores}
        if len(indices) != len(scores):
            raise ValueError('duplicate scored episode')
        registry = directory / 'registry'
        current = cli(plan['node'], root / 'runtime', 'runtime-config', '--registry', str(registry), '--mode', 'enforce')
        for out in sorted((directory / 'episodes').iterdir()):
            if not out.is_dir() or not out.name.isdecimal() or int(out.name) in indices:
                continue
            i = int(out.name)
            if root == OSWORLD and startup_failure(out):
                retry.append(out)
                continue
            result = read(out / 'result.json')
            source = read(out / 'batch-source.json')
            job = manifest['tasks'][i - 1]
            cfg = read(out.with_suffix('.config.json'))
            if (not 1 <= i <= len(manifest['tasks']) or read(out.with_suffix('.task.json')) != job
                    or result.get('official_score') is None or result.get('error') or result.get('grading_error')
                    or result.get('outcome_kind') == 'engineering_failure'
                    or (result.get('outcome_kind') == 'resource_limit' and result.get('model_requests') == 0
                        and result.get('executed_batches') == 0)
                    or cfg.get('collaboration_source_sha256') != plan['runtime_sha256']
                    or cfg.get('online_ablation_arm') != arm or cfg.get('task_id') != job['id']
                    or cfg.get('shared_budget') != launch['shared_budget']
                    or cfg.get('collaboration_evolution') != current['config']
                    or source.get('taskId') != job['id']
                    or source.get('collaborationEvolution') != current['config']
                    or not source.get('halted') or not any(e.get('type') == 'halt'
                      and e.get('reason') == source['halted'] for e in source.get('events', []))):
                raise ValueError(f'{arm}/{out.name} failed drain provenance checks')
            scores.append({'index': i, 'task_id': job['id'], 'official_score': result['official_score'],
                           'version': current['registry_version_id'], 'policy_id': current['config']['version_id'],
                           'result_file': str(out / 'result.json')})
        scores.sort(key=lambda row: row['index'])
        snapshots[arm] = status
    return snapshots, retry


def launch_stream(root, plan, launch, log):
    python = plan['python']
    cmd = [python, str(WRAPPER), python, '-u']
    if root == OSWORLD:
        cmd += [str(root / 'run_online.py'), '--resume']
    else:
        cmd += [str(MINI / 'stream_runner.py'), str(root), '--arms', *launch['arms'], '--resume',
                '--eight-after', *(str(launch['eight_after'][a]) for a in launch['arms']),
                '--budget-limit-cny', str(launch['shared_budget']['total_limit_cny'])]
    return subprocess.Popen(cmd, cwd=root, stdin=subprocess.DEVNULL, stdout=log,
                            stderr=subprocess.STDOUT, start_new_session=True)


def run(root, stage, expected):
    if root not in (MINI, CONTROL, OSWORLD):
        raise ValueError('unexpected experiment')
    plan = read(root / 'plan.json')
    launch = read(root / 'stream-launch.json')
    pid = launch['pid']
    old = root / 'runtime'
    lockfile = root / 'stream-runner.lock'
    lock_pid = int(lockfile.read_text()) if root == OSWORLD else read(lockfile)['pid']
    expected_arms = {MINI: {'full','without_local','without_task'}, CONTROL: {'without_collaboration'},
                     OSWORLD: {'full','without_local','without_task','without_collaboration'}}
    if lock_pid != pid or set(launch['arms']) != expected_arms[root]:
        raise ValueError('unexpected dispatcher or arm set')
    command = (Path('/proc') / str(pid) / 'cmdline').read_bytes().split(b'\0')
    entry = str(root / 'run_online.py') if root == OSWORLD else str(MINI / 'stream_runner.py')
    if os.fsencode(entry) not in command or (root != OSWORLD and os.fsencode(root) not in command):
        raise ValueError('dispatcher PID does not belong to target')
    if cli(plan['node'], old, 'lock')['sha256'] != plan['runtime_sha256'] or launch['runtime_sha256'] != plan['runtime_sha256']:
        raise ValueError('running source lock changed')
    if cli(plan['node'], stage, 'lock')['sha256'] != expected:
        raise ValueError('staged source lock changed')
    if not os.environ.get(read(root / 'base-config.json')['api_key_env']):
        raise ValueError('credential wrapper missing')
    budget = launch['shared_budget']
    with sqlite3.connect(Path(budget['path']).as_uri()+'?mode=ro',uri=True) as db:
        limits = dict(db.execute('SELECT name,amount FROM limits'))
        if (limits.get('total') != budget['total_limit_cny']
                or limits.get('bucket:'+budget['bucket']) != budget['bucket_limit_cny']):
            raise ValueError('shared ledger limits changed')
    statusfile = root / 'recovery-handover.json'
    archive = root / 'before-budget-recovery'
    if archive.exists():
        raise ValueError('recovery archive already exists')
    replacement = root / 'runtime-budget-recovery-stage'
    if not replacement.exists():
        shutil.copytree(stage, replacement, ignore=shutil.ignore_patterns('__pycache__'))
    if cli(plan['node'], replacement, 'lock')['sha256'] != expected:
        raise ValueError('replacement differs')
    manifest = read(root / ('manifest.json' if root == OSWORLD else plan.get('execution_manifest', 'manifest-300.json')))
    deadline = time.monotonic() + 7200
    save(statusfile, {'state':'waiting_for_safe_window','old_pid':pid,'runtime_sha256':expected})
    paused = terminated = False
    try:
        while time.monotonic() < deadline:
            check_stop(root)
            if not alive(pid):
                raise ValueError('old dispatcher exited before handover')
            if not ready(root, launch):
                time.sleep(2)
                continue
            os.kill(pid, signal.SIGSTOP)
            paused = True
            while '\nState:\tT' not in (Path('/proc') / str(pid) / 'status').read_text():
                if time.monotonic() >= deadline:
                    raise TimeoutError('could not pause dispatcher')
                time.sleep(.05)
            if ready(root, launch):
                break
            os.kill(pid, signal.SIGCONT)
            paused = False
        else:
            raise TimeoutError('no safe handover window')
        save(statusfile, {'state':'draining','old_pid':pid,'runtime_sha256':expected})
        while any(alive(child) for child in children(pid)):
            check_stop(root)
            if time.monotonic() >= deadline:
                raise TimeoutError('old workers did not drain')
            time.sleep(2)
        for directory, work in unfinished(root, launch):
            if not (work / 'evaluation-result.json').exists():
                raise ValueError(f'old evaluator did not commit {directory.name}/{work.name}')
            recover_evaluation(root, plan, directory, work)
        snapshots, retry = drain_episodes(root, plan, launch, manifest)
        archive.mkdir()
        for f in (root/'plan.json', root/'stream-launch.json'):
            shutil.copyfile(f, archive/f.name)
        registries = {}
        for arm in launch['arms']:
            directory = root / 'arms' / arm / 'registry'
            if (directory / '.experience-store.lock').exists():
                raise ValueError('registry still has writer')
            f = directory / 'experience-store.json'
            original = read(f)
            if original['runtime_sha256'] != plan['runtime_sha256']:
                raise ValueError('registry source differs')
            shutil.copyfile(f, archive / f'{arm}-registry.json')
            validation = archive / arm
            validation.mkdir()
            save(validation / 'experience-store.json', dict(original, runtime_sha256=expected))
            before = cli(plan['node'], old, 'runtime-config', '--registry', str(directory), '--mode', 'enforce')
            after = cli(plan['node'], replacement, 'runtime-config', '--registry', str(validation), '--mode', 'enforce')
            if dict(before, runtime_sha256=expected) != after:
                raise ValueError('active graph or memory would change during migration')
            registries[f] = validation / 'experience-store.json'
        check_stop(root)
        updated = dict(plan, runtime_sha256=expected, resume_from_runtime_sha256=plan['runtime_sha256'])
        with (root / 'budget-recovery-stream.log').open('x') as log:
            os.kill(pid, signal.SIGKILL)
            terminated = True
            try:
                lockfile.rename(archive / lockfile.name)
                old.rename(archive / 'runtime')
                replacement.rename(old)
                for f, validation in registries.items():
                    save(f, read(validation))
                for arm, status in snapshots.items():
                    save(root / 'arms' / arm / 'status.json', status)
                for out in retry:
                    dest = archive / 'pre-model-failures' / out.parent.parent.name / out.name
                    dest.parent.mkdir(parents=True,exist_ok=True)
                    out.rename(dest)
                    for suffix in ('.log','.config.json','.task.json'):
                        f = out.with_suffix(suffix)
                        if f.exists():
                            f.rename(dest / f.name)
                save(root / 'plan.json', updated)
                new = launch_stream(root, updated, launch, log)
            except Exception:
                if (archive / 'runtime').exists():
                    if old.exists():
                        old.rename(replacement)
                    (archive / 'runtime').rename(old)
                for f in registries:
                    save(f, read(archive / f'{f.parent.parent.name}-registry.json'))
                save(root / 'plan.json', plan)
                if lockfile.exists():
                    lockfile.rename(archive / 'rollback-lock')
                launch_stream(root, plan, launch, log)
                raise
        save(statusfile, {'state':'launched','pid':new.pid,'old_pid':pid,'runtime_sha256':expected,
                          'preserved_scores':{arm:len(s['results']) for arm,s in snapshots.items()}})
    except Exception as error:
        save(statusfile, {'state':'failed','error':str(error),'old_pid':pid,'runtime_sha256':expected})
        raise
    finally:
        if paused and not terminated and alive(pid):
            os.kill(pid, signal.SIGCONT)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('root',type=Path)
    parser.add_argument('stage',type=Path)
    parser.add_argument('sha')
    args = parser.parse_args()
    run(args.root,args.stage,args.sha)
