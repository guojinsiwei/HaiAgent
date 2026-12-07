"""One-time handoff from the drained recorded30 supervisor to its four remaining tasks."""
import fcntl
import hashlib
import json
import os
import sqlite3
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path


HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
CAMPAIGN = 'tb2-hld-v7-repair-recorded30-6c3b426a130b-9e0ccdc88cf6'
ADDITIONAL = {'path-tracing', 'sparql-university', 'overfull-hbox', 'video-processing'}
TERMINAL = {'done', 'engineering_failure'}


def require(condition, message):
    if not condition:
        raise RuntimeError(message)


def read(path):
    return json.loads(path.read_bytes())


def now():
    return datetime.now(timezone.utc).isoformat()


def controls(scope, scope_bytes):
    for parent in (ROOT, HERE):
        for name in ('USER-STOP', 'USER_STOP', 'STOP', 'PAID_START_HOLD'):
            require(not (parent / name).exists(), f'New stop or hold at {parent.name}/{name}')
    require((HERE / 'scope.json').read_bytes() == scope_bytes, 'Scope changed')
    raw = (ROOT / 'control.json').read_bytes()
    require(hashlib.sha256(raw).hexdigest() == scope['control_sha256'], 'Control changed')
    control = json.loads(raw)
    require(control.get('command') == 'drain' and
            control.get('supervisor_identity') == scope['supervisor_identity'], 'Wrong drain identity')


def restricted_checkpoint(checkpoint, scope):
    old = scope['already_started']
    additional = set(scope['additional'])
    require(checkpoint.get('supervisor_identity') == scope['supervisor_identity'], 'Supervisor changed')
    require(checkpoint.get('state') == 'drained' and checkpoint.get('active') == [] and
            checkpoint.get('phase') == 'first', 'Original checkpoint not drained')
    require(not checkpoint.get('auth_paused') and not checkpoint['spending'].get('halt_reason'),
            'Native authentication or budget hold')
    rows = checkpoint['rows']
    tasks = {row['task'] for row in rows}
    require(len(rows) == len(tasks) == 30 and set(old) | additional <= tasks, 'Task set mismatch')
    require(len({row['job'] for row in rows}) == len(rows), 'Duplicate job')
    paused = []
    for row in rows:
        task = row['task']
        require(row.get('arm') == 'hld-new' and row.get('stage') == 'first', 'Unexpected arm or stage')
        if task in old:
            require(row.get('attempt_id') == old[task] and row['state'] in TERMINAL,
                    f'Original attempt incomplete or changed on {task}')
            continue
        require(not row.get('attempt_id') and row['state'] == 'pending', f'Unexpected admission on {task}')
        if task not in additional:
            row['state'] = 'paused_by_user'
            paused.append(task)
    require(len(paused) == 18, 'Wrong exclusion count')
    return sorted(paused)


def verify_ledger(checkpoint, scope):
    jobs = {row.get('budget_job') or row['job'] for row in checkpoint['rows']
            if row['task'] in scope['already_started']}
    uri = (ROOT / 'spending.sqlite').as_uri() + '?mode=ro'
    with sqlite3.connect(uri, uri=True) as db:
        paid_jobs = {r[0] for r in db.execute('SELECT DISTINCT job FROM calls')}
    require(paid_jobs <= jobs, 'Ledger has admissions beyond the original eight')


def record_once(path, data):
    # The hard link publishes only the complete, fsynced record. Never overwrite a prior intent.
    import tempfile
    with tempfile.NamedTemporaryFile(dir=HERE, delete=False) as temp:
        try:
            temp.write(data)
            temp.flush()
            os.fsync(temp.fileno())
            os.link(temp.name, path)
            directory = os.open(HERE, os.O_RDONLY | os.O_DIRECTORY)
            try:
                os.fsync(directory)
            finally:
                os.close(directory)
        finally:
            os.unlink(temp.name)


def run():
    require(ROOT.name == CAMPAIGN and HERE.name == 'reduced12', 'Wrong deployment directory')
    sys.path.insert(0, str(ROOT))
    from storage import atomic_json, supervisor_lock
    from recovery import owned_alive, process_identity

    def stage(state, **fields):
        atomic_json(HERE / 'stage.json', dict(state=state, utc=now(), **fields))

    with (HERE / 'handoff.lock').open('a') as handle:
        fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
        intent = HERE / 'resume-intent.json'
        require(not intent.exists(), 'Existing launch intent requires inspection')
        previous = read(HERE / 'stage.json') if (HERE / 'stage.json').exists() else {}
        require(previous.get('state') not in {'stopped', 'failed', 'resumed'}, 'Handoff already closed')
        try:
            raw = (HERE / 'scope.json').read_bytes()
            scope = json.loads(raw)
            old = scope['already_started']
            require(scope['campaign'] == CAMPAIGN and len(old) == len(set(old.values())) == 8 and
                    all(isinstance(v, str) and len(v) == 32 for v in old.values()) and
                    len(scope['additional']) == 4 and set(scope['additional']) == ADDITIONAL and
                    set(old).isdisjoint(ADDITIONAL), 'Scope invalid')
            controls(scope, raw)
            key = json.loads(sys.stdin.buffer.readline(65536))['key']
            require(isinstance(key, str) and bool(key.strip()), 'Missing launch credential')
            old_id = scope['supervisor_identity']
            stage('waiting_for_drain', original=old_id, handoff_identity=process_identity(os.getpid()))
            while owned_alive(old_id):
                controls(scope, raw)
                time.sleep(3)
            controls(scope, raw)
            backup = HERE / 'admissions-before-reduction.json'
            with supervisor_lock(ROOT):
                controls(scope, raw)
                current = (ROOT / 'admissions.json').read_bytes()
                # Permit restart before launch-intent publication, without touching a live supervisor.
                source = backup.read_bytes() if backup.exists() else current
                checkpoint = json.loads(source)
                excluded = restricted_checkpoint(checkpoint, scope)
                require(current == source or json.loads(current) == checkpoint, 'Checkpoint changed independently')
                verify_ledger(checkpoint, scope)
                health = read(ROOT / 'health.json')
                require(health.get('state') == 'drained' and health.get('active') == [] and
                        health.get('supervisor_identity') == old_id, 'Health does not corroborate drain')
                if not backup.exists():
                    record_once(backup, current)
                controls(scope, raw)
                atomic_json(ROOT / 'admissions.json', checkpoint)
                require(read(ROOT / 'admissions.json') == checkpoint, 'Reduced checkpoint not durable')
                stage('restricted', excluded=excluded, remaining=scope['additional'])
            # Native --resume performs sealed-source, reconciliation and Docker prechecks itself.
            controls(scope, raw)
            record_once(intent, json.dumps(dict(utc=now(), remaining=scope['additional'])).encode())
            stage('resuming', remaining=scope['additional'])
            controls(scope, raw)
            result = subprocess.run([str(ROOT / 'venv/bin/python'), str(ROOT / 'campaign.py'), '--resume'],
                                    cwd=ROOT, input=json.dumps({'key': key}).encode() + b'\n',
                                    stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, timeout=120)
            del key
            require(result.returncode == 0, f'Native resume exited {result.returncode}')
            ack = json.loads(result.stdout.splitlines()[-1])
            require(ack.get('detached') is True and type(ack.get('pid')) is int, 'Missing native acknowledgement')
            new_id = process_identity(ack['pid'])
            require(new_id and new_id != old_id, 'New supervisor identity unavailable')
            stage('resumed', supervisor_identity=new_id, remaining=scope['additional'], excluded=excluded)
        except Exception as exc:
            # RuntimeError strings above and from native lock code never contain the supplied key.
            reason = str(exc) if type(exc) is RuntimeError else type(exc).__name__
            stopped = reason.startswith(('New stop or hold', 'Control changed', 'Scope changed'))
            stage('stopped' if stopped else 'failed', reason=reason)
            return 1
    return 0


if __name__ == '__main__':
    sys.exit(run())
