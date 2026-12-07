"""Archive proved zero-action authentication failures and resume with credentials."""
from pathlib import Path
import hashlib
import json
import os
import signal
import sqlite3
import subprocess
import time

ROOT = Path('/data/share/lizh639/jz-live-validation-20261104/miniwob-restart-20261106')
OLD = ROOT.parent / 'miniwob-online-20261105'
WRAPPER = '/data/share/lizh639/cm-live-validation-20261103/run_with_credential.py'
ARMS = ('full', 'without_local', 'without_task')


def read(path):
    return json.loads(path.read_bytes())


def save(path, value):
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2), encoding='utf-8')


def registry_hash(path):
    return {str(p.relative_to(path)): hashlib.sha256(p.read_bytes()).hexdigest()
            for p in path.rglob('*') if p.is_file()}


def ledger_state(path):
    with sqlite3.connect(Path(path).as_uri() + '?mode=ro', uri=True) as db:
        return {'limits': list(db.execute('SELECT * FROM limits ORDER BY name')),
                'calls_hash': hashlib.sha256(repr(list(db.execute('SELECT * FROM calls ORDER BY rowid'))).encode()).hexdigest(),
                'totals': list(db.execute('SELECT status,COUNT(*),SUM(charge) FROM calls GROUP BY status'))}


def main():
    assert Path(__file__).resolve().parent == ROOT
    marker = ROOT / 'credential-bootstrap-repair.json'
    assert not marker.exists(), 'one-shot repair already recorded'
    selections = [(ROOT, a, 0) for a in ARMS] + [(OLD, 'without_collaboration', 40)]
    plan = read(ROOT / 'plan.json')
    before = ledger_state(plan['shared_budget']['path'])
    checks = []
    for root, arm, boundary in selections:
        armroot = root / 'arms' / arm
        state = read(armroot / 'status.json')
        assert len(state['updates']) == boundary // 10
        assert {r['index'] for r in state['results'] if r['index'] <= boundary} == set(range(1, boundary + 1))
        failed = []
        for out in sorted((armroot / 'episodes').iterdir()):
            if not out.is_dir() or not out.name.isdigit() or int(out.name) <= boundary:
                continue
            result = read(out / 'result.json')
            events = [json.loads(s) for s in (out / 'transport-events.jsonl').read_text().splitlines() if s]
            assert result['outcome_kind'] == 'engineering_failure' and result['executed_batches'] == 0
            assert events and all(e['phase'] in ('metadata_start', 'http_error') for e in events)
            assert all(e['detail'] == {'status': 400, 'post_started': False} for e in events if e['phase'] == 'http_error')
            assert any(e['phase'] == 'http_error' for e in events)
            failed.append(out.name)
        assert failed and all(f'{r["index"]:03d}' in failed for r in state['results'] if r['index'] > boundary)
        checks.append((root, arm, boundary, state, failed, registry_hash(armroot / 'registry')))
    # Only these stopped dispatchers belong to the failed credential bootstrap.
    for pid, root in ((256226, ROOT), (256227, OLD)):
        proc = Path('/proc') / str(pid)
        args = (proc / 'cmdline').read_bytes().decode().split('\0')
        assert str(ROOT / 'stream_runner.py') in args and str(root) in args
        assert '\nState:\tT' in (proc / 'status').read_text()
        assert not (proc / 'task' / str(pid) / 'children').read_text().strip()
    for pid in (256226, 256227):
        os.kill(pid, signal.SIGKILL)
    time.sleep(.2)
    archive_name = 'engineering-attempts/credential-bootstrap-20261106'
    audit = []
    for root, arm, boundary, state, failed, registry_before in checks:
        armroot = root / 'arms' / arm
        archive = armroot / archive_name
        archive.mkdir(parents=True, exist_ok=False)
        (armroot / 'status.json').rename(archive / 'status.before.json')
        for name in failed:
            for source in (armroot / 'episodes').glob(name + '*'):
                assert source.resolve().is_relative_to((armroot / 'episodes').resolve())
                source.rename(archive / source.name)
        state['results'] = [r for r in state['results'] if r['index'] <= boundary]
        state.update(status='prepared', error=None, engineering_attempts_excluded=len(failed))
        save(armroot / 'status.json', state)
        assert registry_hash(armroot / 'registry') == registry_before
        audit.append({'root': str(root), 'arm': arm, 'retained_completed': boundary,
                      'excluded_zero_action_attempts': failed, 'registry_unchanged': True})
    for root in (ROOT, OLD):
        archive = root / archive_name
        archive.mkdir(parents=True, exist_ok=False)
        for name in ('stream-runner.lock', 'stream-launch.json', 'stream-completion.json'):
            source = root / name
            if source.exists():
                source.rename(archive / name)
    after = ledger_state(plan['shared_budget']['path'])
    assert before == after, 'ledger must remain byte-for-byte identical at record level'
    save(marker, {'status': 'repaired', 'time': time.time(), 'arms': audit,
                  'reason': 'credential wrapper omitted from dispatcher bootstrap; metadata HTTP400 before POST',
                  'ledger_before': before, 'ledger_after': after, 'unsettled_reservations_preserved': True})
    launches = []
    for root, arms in ((ROOT, ARMS), (OLD, ('without_collaboration',))):
        with (ROOT / ('credential-launch-new.log' if root == ROOT else 'credential-launch-control.log')).open('x') as log:
            process = subprocess.Popen([plan['python'], WRAPPER, plan['python'], '-u',
                str(ROOT / 'stream_runner.py'), str(root), '--arms', *arms, '--resume'],
                cwd=root, stdout=log, stderr=subprocess.STDOUT, start_new_session=True)
        launches.append({'root': str(root), 'arms': list(arms), 'pid': process.pid})
    save(ROOT / 'credential-launch.json', {'time': time.time(), 'launches': launches, 'workers_total': 8})
    print(json.dumps({'launches': launches, 'repairs': audit, 'budget': after['totals']}))


if __name__ == '__main__':
    main()
