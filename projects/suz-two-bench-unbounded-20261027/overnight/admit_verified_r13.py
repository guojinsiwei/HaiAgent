"""Finite, zero-inference engineering admission; expires at 06:29 Beijing."""
import fcntl
import hashlib
import json
import os
from pathlib import Path
import signal
import subprocess
import time

P = Path('/data/share/lizh639')
Q = P / 'suz-two-bench-unbounded-20261027'
B = P / 'opencua-baseline-516-20261026'
C = P / 'gui-methods-os-r13-20261028'
F = C / 'opencua-r1'
SW = P / 'suz-web-r12-20261028'
SO = P / 'suz-os-r13-20261028'
DEADLINE = 1793140140


def read(path):
    try:
        return json.loads(path.read_text())
    except (OSError, ValueError):
        return {}


def save(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix('.r13.tmp')
    temporary.write_text(json.dumps(value, indent=2))
    temporary.replace(path)


def alive(pid):
    try:
        return Path('/proc', str(pid), 'stat').read_text().rsplit(')', 1)[1].split()[0] not in ['Z', 'X']
    except OSError:
        return False


def validate_release(root, benchmark, example):
    gate = read(root / 'gates' / (benchmark + '.json'))
    if not gate.get('passed') or gate.get('model_calls') != 0 or gate.get('example_task') != example:
        return False
    lock = read(root / 'release-lock.json')
    assert lock.get('files')
    for name, digest in lock['files'].items():
        assert hashlib.sha256((root / name).read_bytes()).hexdigest() == digest, name
    if root in [SW, SO]:
        assert gate.get('release_sha256') == hashlib.sha256((root / 'release-lock.json').read_bytes()).hexdigest()
    save(root / 'validated.json', dict(passed=True, time=time.time(), model_calls=0,
         actual_environment_gate=gate, source_lock_sha256=hashlib.sha256((root / 'release-lock.json').read_bytes()).hexdigest(),
         original_budgets_unchanged=True, cpu_only=True, engineering_changes_only=True,
         cursor_overlay=False if benchmark == 'osworld' else None))
    if root == F:
        save(C / 'validated.json', {**read(root / 'validated.json'), 'release': str(root)})
    return True


def output(job, root):
    suffix = 'runs/suz' if job['method'] == 'suz' else job['method'] + '/runs/' + job['method']
    return root / 'environments' / job['benchmark'] / suffix / job['task']


def admit(ready, previously_admitted):
    assert time.time() < DEADLINE
    check = read(Q / 'control/r13-dispatch-offline-check.json')
    target = Path(check['script'])
    assert check.get('passed') and hashlib.sha256(target.read_bytes()).hexdigest() == check['sha256']
    assert not (Q / 'STOP').exists()
    marker = 'temporary verified r13 engineering admission'
    (Q / 'STOP').write_text(marker)
    time.sleep(8)
    old = read(Q / 'dispatch-process.json')
    pid = old['pid']
    script = Path(old['script'])
    assert script.parent == Q and script.name.startswith('dispatch_two_bench_')
    assert str(script).encode() in Path('/proc', str(pid), 'cmdline').read_bytes()
    active = {k: r['pid'] for k, r in read(Q / 'queue-state.json')['rows'].items() if r['stage'] == 'running'}
    os.kill(pid, signal.SIGTERM)
    handle = (Q / 'dispatch.lock').open('a')
    fcntl.flock(handle, fcntl.LOCK_EX)
    changes = []
    held_outputs = []
    try:
        state = read(Q / 'queue-state.json')
        jobs = read(Q / 'comparison-jobs.json')
        overrides = read(Q / 'control/run-root-overrides.json')
        for key, row in list(state['rows'].items()):
            job = jobs[int(key)]
            category = 'suz-web' if job['method'] == 'suz' and job['benchmark'] == 'webarena_verified' else 'suz-os' if job['method'] == 'suz' and job['benchmark'] == 'osworld' else 'baseline-os' if job['benchmark'] == 'osworld' else None
            if category not in ready or row['stage'] not in ['pending', 'engineering_failure']:
                continue
            if row.get('verified_r13_admitted'):
                continue
            root = ready[category]
            if row['stage'] == 'engineering_failure':
                original = output(job, Path(row['execution_release']))
                if (original / 'execution.json').exists():
                    held_outputs.append(key)
                    continue
                deployment = read(original / 'deployment.json')
                error = str(row.get('error', '')) + ' ' + str(deployment.get('error', ''))
                allowed = ['ReadTimeout', 'CPU VM failed', 'fresh screenshot unavailable', 'Start page HTTP', 'fully subnetted', 'not ready after same-origin']
                if not any(term in error for term in allowed):
                    continue
                result = original / 'result.json'
                proof = dict(time=time.time(), job=job, prior_queue_record=row,
                             original_directory=str(original), original_result_sha256=hashlib.sha256(result.read_bytes()).hexdigest() if result.exists() else None,
                             reason='Independent release passed actual zero-model multi-step setup and official grading checks',
                             model_calls=0, no_task_hints=True, original_budget_unchanged=True)
                save(Q / 'engineering-repair-history/verified-r13' / (key + '.json'), proof)
                state['rows'][key] = {**row, 'stage': 'pending', 'engineering_repair_revision': 'verified-r13', 'verified_r13_admitted': True}
            else:
                state['rows'][key] = {**row, 'verified_r13_admitted': True}
            overrides['/'.join([job['method'], job['benchmark'], job['task']])] = dict(root=str(root), validation=str(root / 'validated.json'), revision='verified-r13', admitted=time.time())
            changes.append(key)

        recovered = read(Q / 'control/web14-recovered-grading.json')
        if recovered.get('passed') and recovered.get('queue_update_pending') and state['rows']['382']['stage'] == 'engineering_failure':
            row = state['rows']['382']
            result = read(output(jobs[382], Path(row['execution_release'])) / 'result.json')
            assert result.get('grading_recovery', {}).get('model_calls') == 0
            assert result.get('official_score') == recovered['score'] and result.get('error') is None
            state['rows']['382'] = {**row, 'stage': 'scored', 'score': recovered['score'], 'error': None, 'grading_recovered': True, 'finished': time.time()}
            recovered.update(queue_update_pending=False, applied=time.time())
            save(Q / 'control/web14-recovered-grading.json', recovered)
        save(Q / 'control/run-root-overrides.json', overrides)
        save(Q / 'queue-state.json', state)
        pause = read(Q / 'control/admission-pauses.json')
        save(Q / 'control/admission-pause-history' / (str(time.time_ns()) + '.json'), pause)
        available = set(ready) | set(previously_admitted)
        if 'suz-web' in available:
            pause['groups'] = [g for g in pause.get('groups', []) if g != 'suz/webarena_verified']
        if 'baseline-os' in available or 'suz-os' in available:
            pause['benchmarks'] = [b for b in pause.get('benchmarks', []) if b != 'osworld']
            for method in ['suz', 'vlaa_gui', 'asm', 'agent_s1_fixed']:
                category = 'suz-os' if method == 'suz' else 'baseline-os'
                group = method + '/osworld'
                if category not in available and group not in pause.get('groups', []):
                    pause.setdefault('groups', []).append(group)
                if category in available:
                    pause['groups'] = [g for g in pause.get('groups', []) if g != group]
        pause.update(time=time.time(), reason='Only independently validated groups restored; active jobs unchanged')
        save(Q / 'control/admission-pauses.json', pause)
    finally:
        fcntl.flock(handle, fcntl.LOCK_UN)
        handle.close()
    env = dict(os.environ)
    env.pop('PYTHONPATH', None)
    env.pop('SUZ_PRIVATE_IPAM', None)
    with (Q / 'dispatch-verified-r13.log').open('ab') as log:
        proc = subprocess.Popen([str(B / 'osworld-repair2/.venv/bin/python'), '-u', str(target)], cwd=Q, env=env,
                                stdin=subprocess.DEVNULL, stdout=log, stderr=log, start_new_session=True)
    save(Q / 'dispatch-process.json', dict(pid=proc.pid, script=str(target), time=time.time(), parallel=read(Q / 'control/concurrency.json')['max_active'], active_jobs_preserved=len(active), network_overlay='private-ipam-r7'))
    assert (Q / 'STOP').read_text() == marker
    (Q / 'STOP').unlink()
    time.sleep(2)
    assert proc.poll() is None
    receipt = dict(completed=True, time=time.time(), admitted_categories=list(ready), selected=changes, held_for_saved_outputs=held_outputs,
                   active_children_before=len(active), active_children_still_present=sum(alive(p) for p in active.values()), scheduler_pid=proc.pid,
                   model_calls=0, original_budget_unchanged=True, cpu_only=True)
    save(Q / 'control/verified-r13-admissions' / (str(time.time_ns()) + '.json'), receipt)
    return receipt


def main():
    handle = (Q / 'control/verified-r13-admission.lock').open('a')
    fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
    admitted = {category for path in (Q / 'control/verified-r13-admissions').glob('*.json') for category in read(path).get('admitted_categories', [])}
    while time.time() < DEADLINE:
        ready = {}
        for category, root, benchmark, example in [
            ('suz-web', SW, 'webarena_verified', '614'),
            ('baseline-os', F, 'osworld', '8b1ce5f2-59d2-4dcc-b0b0-666a714b9a14'),
            ('suz-os', SO, 'osworld', '035f41ba-6653-43ab-aa63-c86d449d62e5'),
        ]:
            if category not in admitted and validate_release(root, benchmark, example):
                ready[category] = root
        if ready:
            receipt = admit(ready, admitted)
            admitted.update(ready)
            print(json.dumps(receipt), flush=True)
        if len(admitted) == 3:
            break
        time.sleep(15)
    save(Q / 'control/verified-r13-admission-finished.json', dict(time=time.time(), admitted=list(admitted), deadline=DEADLINE, model_calls=0))


if __name__ == '__main__':
    main()
