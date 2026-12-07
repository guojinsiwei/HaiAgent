"""Resume only an exited arm, retaining scores, versions, calls and skips."""
import argparse
import copy
import fcntl
import json
import os
from pathlib import Path
import sys
import time


def main(root, arm):
    sys.path.insert(0, str(root / 'runtime'))
    sys.path.insert(0, str(root / 'runtime/yz_source'))
    from additive.launch import config_for, cpu_factory, transport, write
    from additive.client import MeteredModelClient
    from additive.evolution import Registry, LearningFunction, LearningStopped
    from additive.experiment import EpisodeEvaluator, _run_owned, run_heldout
    from additive.prepare import verify_prepared
    from python.evaluation_runner import desktop_frame_stats
    plan = verify_prepared(root / 'prepared')
    armroot = root / 'arms' / arm
    lock = (armroot / 'resume.lock').open('a')
    fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    launch = json.loads((root / 'launch.json').read_bytes())
    old = launch['workers'][arm]
    state = Path('/proc') / str(old) / 'stat'
    if old != os.getpid() and state.exists() and state.read_text().split(') ')[1][0] != 'Z':
        raise RuntimeError('original worker still active')
    reportfile = armroot / 'train/status.json'
    report = json.loads(reportfile.read_bytes())
    if report['status'] != 'blocked_engineering':
        raise RuntimeError('only engineering-stopped arms may be resumed')
    stamp = str(int(time.time()))
    write(armroot / ('before-resume-' + stamp + '.json'), report)
    cfg = config_for(root, arm)
    registry = Registry(armroot / 'train/registry', cfg)
    environment = Path(json.loads((root / 'cpu-pin.json').read_bytes())['environment'])
    sys.path.insert(0, str(environment))
    original = cpu_factory(environment, root)
    stop = lambda: (root / 'USER-STOP.json').exists()
    budget = 150
    key = root.parent.parent / '.runtime-secrets/taotoken-backup-20261028.key'
    def clients(directory, purpose):
        return MeteredModelClient(cfg, transport(root, budget, key), directory)
    clients.live = True
    def environments(task):
        env = original(task)
        def reset(**kwargs):
            observation = env.desktop.reset(**kwargs)
            start = time.monotonic()
            samples = []
            consecutive = 0
            while time.monotonic() - start < 180:
                if stop():
                    raise RuntimeError('user_stop')
                raw = env.desktop.controller.get_screenshot()
                stats = desktop_frame_stats(raw)
                consecutive = consecutive + 1 if stats['nonblack'] else 0
                samples.append(stats)
                if consecutive >= 2 and time.monotonic() - start >= 8:
                    write(env.probe_dir / 'readiness-recovery.json',
                          {'criterion': 'two decoded nonblack desktop frames; animation allowed',
                           'samples': samples})
                    return {**observation, 'screenshot': raw}
                time.sleep(2)
            raise TimeoutError('no decoded nonblack desktop frames')
        env.reset = reset
        return env
    environments.live = True
    evaluator = None
    if cfg['features']['task_memory']:
        evaluator = EpisodeEvaluator(cfg, [t for t in plan['tasks'] if t['split'] in ('development', 'validation')],
                                     armroot / ('recovery-evaluation-' + stamp), clients, environments,
                                     stop_requested=stop)
    train = [t for t in plan['tasks'] if t['split'] == 'train']
    pending = []
    consumed = set(registry._read()['training_trajectories'])
    for index, result in enumerate(report['results'], 1):
        path = armroot / 'train' / ('task-%04d' % index) / 'episode/trajectory.json'
        if result['status'] == 'engineering_failure':
            result['skip_kind'] = 'engineering_skip'
            continue
        if path.exists():
            trace = json.loads(path.read_bytes())
            if trace['completed'] and trace['task_id'] not in consumed:
                pending.append(trace)
    report['status'] = 'running'
    report['recovery_pid'] = os.getpid()
    write(armroot / 'recovery.json', {'pid': os.getpid(), 'old_pid': old,
          'started': time.time(), 'change': 'animation-tolerant startup; prior engineering episode skipped'})
    write(reportfile, report)
    for index in range(len(report['results']), len(train)):
        if stop():
            report['status'] = 'paused'
            break
        case = armroot / 'train' / ('task-%04d' % (index + 1))
        if case.exists():
            raise RuntimeError('unreconciled episode directory; refusing replay')
        result = _run_owned(cfg, clients, environments, train[index], case, 'episode', registry.current(), stop)
        if result['status'] == 'engineering_failure':
            result['skip_kind'] = 'budget_skip' if 'budget' in str(result['error']).lower() else 'engineering_skip'
        report['results'].append(result)
        write(reportfile, report)
        if result['status'] == 'paused':
            report['status'] = 'paused'
            break
        if result['status'] == 'engineering_failure':
            if 'Shared' in str(result['error']):
                report['status'] = 'blocked_shared_budget'
                break
            continue
        if evaluator is not None:
            pending.append(json.loads((case / 'episode/trajectory.json').read_bytes()))
        if evaluator is not None and len(pending) >= 8:
            folder = armroot / 'train' / ('recovery-update-%04d' % (index + 1))
            folder.mkdir()
            client = clients(folder / 'model', 'learning')
            learner = LearningFunction(cfg, registry, client, stop_requested=stop)
            try:
                update = learner.learn(pending)
            finally:
                client.close()
            pending = []
            update['evaluations'] = []
            for lane in update['lanes'].values():
                cid = lane.get('candidate_id')
                if cid is None:
                    continue
                verdict = learner.evaluate(cid, evaluator)
                if verdict['status'] == 'stale_parent':
                    rebased = learner.rebase(cid)
                    verdict = (learner.evaluate(rebased['candidate_id'], evaluator)
                               if rebased['status'] == 'proposed' and rebased['candidate_id'] != cid else rebased)
                update['evaluations'].append(verdict)
            write(folder / 'summary.json', update)
            report['updates'].append(update)
            write(reportfile, report)
    else:
        report['status'] = 'completed'
    report['pending_training_task_ids'] = [t['task_id'] for t in pending]
    write(reportfile, report)
    if report['status'] == 'completed' and not stop():
        run_heldout(cfg, [t for t in plan['tasks'] if t['split'] == 'heldout'], armroot / 'heldout',
                    clients, environments, registry=registry, stop_requested=stop)


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--root', type=Path, required=True)
    parser.add_argument('--arm', required=True)
    args = parser.parse_args()
    main(args.root.resolve(strict=True), args.arm)
