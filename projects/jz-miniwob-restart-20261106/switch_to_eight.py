"""Hand over the two live dispatchers without interrupting learning or replaying GUI."""
from pathlib import Path
import argparse
import json
import os
import signal
import subprocess
import time

from stream_runner import accounting, eight_task_schedule


HERE = Path(__file__).resolve().parent
ROOTS = (HERE, HERE.parent / 'miniwob-online-20261105')
STOP_MARKERS = ('USER-STOP.json', 'STOP-REQUEST.json', 'ERROR-STOP.json')


def read(path):
    return json.loads(path.read_bytes())


def save(path, value):
    tmp = path.with_suffix('.tmp')
    tmp.write_text(json.dumps(value, indent=2), encoding='utf-8')
    tmp.replace(path)


def unfinished_updates(root, arms):
    pending=[]
    for arm in arms:
        directory = root / 'arms' / arm
        state = read(directory / 'status.json')
        if state['status'] != 'running':
            raise ValueError(f'{arm} is {state["status"]}')
        last = len(state['updates']) * 10
        for work in (directory / 'updates').glob('*'):
            if work.name.isdigit() and int(work.name) > last and not (work / 'summary.json').exists():
                pending.append((directory,work))
    return pending


def can_drain_updates(root, arms, pid):
    commands=[]
    for child in children(pid):
        path=Path('/proc')/str(child)/'cmdline'
        try:
            commands.append(path.read_bytes().decode().split('\0'))
        except FileNotFoundError:
            continue
    return all((work/'evaluation-result.json').is_file() or
               any(str(work/'background.json') in cmd and
                   str(root/'runtime/ablation/online/evaluate.mjs') in cmd for cmd in commands)
               for _,work in unfinished_updates(root,arms))


def recover_evaluation(root, plan, directory, work):
    """Commit the drained evaluator outcome without making another model call."""
    result=read(work/'evaluation-result.json')
    learned=read(work/'learning/status.json')
    state=read(directory/'status.json')
    end=int(work.name)
    before=next(row['version'] for row in state['results'] if row['index']==end)
    current=json.loads(subprocess.check_output([plan['node'],str(root/'runtime/cli.mjs'),
        'runtime-config','--registry',str(directory/'registry'),'--mode','enforce'],text=True))
    version=current['registry_version_id']
    if ((version!=before)!=(result['status']=='promoted') or
        (version!=before and version!=result['candidate_id'])):
        raise ValueError(f'{directory.name} drained evaluator does not match registry')
    first=read(directory/'episodes'/f'{end:03d}'/'batch-source.json')['collaborationEvolution']
    config=current['config']
    summary={'before_version':before,'after_version':version,'learning':learned,'evaluation':result,
             'published':version!=before,'workflow_changed':first.get('workflow')!=config.get('workflow'),
             'task_experiences':sum(x['kind']=='task' for x in config['experiences']),
             'collaboration_experiences':sum(x['kind']=='collaboration' for x in config['experiences']),
             'recovered_after_scheduler_handover':True}
    save(work/'summary.json',summary)


def children(pid):
    result = set()
    for task in (Path('/proc') / str(pid) / 'task').glob('*/children'):
        try:
            result.update(map(int, task.read_text().split()))
        except FileNotFoundError:
            continue
    return result


def alive(pid):
    try:
        return (Path('/proc') / str(pid) / 'stat').read_text().rsplit(')', 1)[1].split()[0] != 'Z'
    except FileNotFoundError:
        return False


def check_stop(root):
    if any((root / marker).exists() for marker in STOP_MARKERS):
        raise RuntimeError(f'{root.name}: stop marker present')


def prepare_handover(root, deadline, drain_evaluators=False):
    check_stop(root)
    lock = root / 'stream-runner.lock'
    launch = read(root / 'stream-launch.json')
    pid, arms = launch['pid'], launch['arms']
    assert read(lock)['pid'] == pid
    args = (Path('/proc') / str(pid) / 'cmdline').read_bytes().decode().split('\0')
    assert str(HERE / 'stream_runner.py') in args and str(root) in args
    def ready():
        return can_drain_updates(root, arms, pid) if drain_evaluators else not unfinished_updates(root, arms)
    if not ready():
        return None

    os.kill(pid, signal.SIGSTOP)
    handed_over = False
    try:
        proc = Path('/proc') / str(pid) / 'status'
        while '\nState:\tT' not in proc.read_text():
            if time.monotonic() >= deadline:
                raise TimeoutError('dispatcher did not pause')
            time.sleep(.1)
        if not ready():
            return None
        while any(alive(child) for child in children(pid)):
            check_stop(root)
            if time.monotonic() >= deadline:
                raise TimeoutError('episode workers did not drain')
            time.sleep(2)

        plan = read(root / 'plan.json')
        base = read(root / 'manifest-300.json')
        accounting(plan['shared_budget'])
        pending=unfinished_updates(root,arms)
        if any(not (work/'evaluation-result.json').is_file() for _,work in pending):
            raise ValueError('a drained evaluator exited without a result; let original dispatcher handle it')
        for directory,work in pending:
            recover_evaluation(root,plan,directory,work)
        boundaries = {}
        for arm in arms:
            directory = root / 'arms' / arm
            state = read(directory / 'status.json')
            scored = {row['index'] for row in state['results']}
            started = scored.copy()
            for episode in (directory / 'episodes').iterdir():
                if episode.is_dir() and episode.name.isdigit():
                    index = int(episode.name)
                    started.add(index)
                    if index not in scored:
                        result = read(episode / 'result.json')
                        if (result.get('official_score') is None or result.get('error')
                                or result.get('grading_error') or result.get('outcome_kind') == 'engineering_failure'
                                or not (episode / 'batch-source.json').is_file()):
                            raise ValueError(f'{arm}/{index} cannot be safely adopted')
            highest = max(started, default=0)
            last=max([len(state['updates'])*10,*(int(p.parent.name)
                for p in (directory/'updates').glob('*/summary.json') if p.parent.name.isdigit())])
            boundary = min(290, last if highest<=last+8 else ((highest + 9) // 10) * 10)
            eight_task_schedule(base, boundary)
            boundaries[arm] = boundary
        check_stop(root)

        archive = root / 'before-eight-task-switch'
        archive.mkdir(exist_ok=False)
        save(archive / 'handover.json', {'pid': pid, 'ten_task_through': boundaries})
        with (root / 'eight-task-stream.log').open('x') as log:
            os.kill(pid, signal.SIGKILL)
            handed_over = True
            lock.rename(archive / lock.name)
            (root / 'stream-launch.json').rename(archive / 'stream-launch.json')
            new = subprocess.Popen([plan['python'], '-u', str(HERE / 'stream_runner.py'),
                str(root), '--arms', *arms, '--resume', '--eight-after',
                *(str(boundaries[arm]) for arm in arms)], cwd=root, stdout=log,
                stderr=subprocess.STDOUT, start_new_session=True)
        return {'pid': new.pid, 'ten_task_through': boundaries}
    finally:
        if not handed_over and alive(pid):
            os.kill(pid, signal.SIGCONT)


def main(restart_only=False):
    assert HERE == Path('/data/share/lizh639/jz-live-validation-20261104/miniwob-restart-20261106')
    config = read(HERE / 'base-config.json')
    if not os.environ.get(config['api_key_env']):
        raise RuntimeError('launch through the existing credential wrapper')
    deadline = time.monotonic() + 2400
    pending = [HERE] if restart_only else list(ROOTS)
    report = {'state': 'waiting', 'streams': {}}
    marker = HERE / 'eight-task-handover.json'
    if marker.exists():
        old=read(marker)
        if not restart_only or old['state']!='timed_out' or HERE.name in old['streams']:
            raise ValueError('handover already started')
        marker.rename(HERE/'eight-task-handover-first-attempt.json')
        report['streams']=old['streams']
    save(marker, report)
    while pending and time.monotonic() < deadline:
        for root in pending[:]:
            try:
                record = prepare_handover(root, deadline,drain_evaluators=restart_only)
                if record is None:
                    continue
            except Exception as error:
                record = {'error': str(error)}
            report['streams'][root.name] = record
            pending.remove(root)
            save(marker, report)
        if pending:
            time.sleep(5)
    report['state'] = 'finished' if not pending else 'timed_out'
    save(marker, report)


if __name__ == '__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('--restart-only',action='store_true')
    main(parser.parse_args().restart_only)
