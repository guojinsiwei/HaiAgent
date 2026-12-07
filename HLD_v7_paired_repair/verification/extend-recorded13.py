"""Release 13 untouched TB2 tasks after the previous 12-task campaign finishes."""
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
PREVIOUS = ROOT / 'reduced12'
CAMPAIGN = 'tb2-hld-v7-repair-recorded30-6c3b426a130b-9e0ccdc88cf6'
TERMINAL = {'done', 'engineering_failure'}


def require(condition, message):
    if not condition:
        raise RuntimeError(message)


def read(path):
    return json.loads(path.read_bytes())


def controls(raw, scope, previous):
    for folder in (ROOT, PREVIOUS, HERE):
        for name in ('USER-STOP', 'USER_STOP', 'STOP', 'PAID_START_HOLD'):
            require(not (folder / name).exists(), f'Stop or hold at {folder.name}/{name}')
    require((HERE / 'scope.json').read_bytes() == raw, 'Scope changed')
    for path, expected in ((PREVIOUS / 'scope.json', scope['reduced_scope_sha256']),
                           (ROOT / 'control.json', previous['control_sha256'])):
        require(hashlib.sha256(path.read_bytes()).hexdigest() == expected, f'Control changed at {path}')


def expand(checkpoint, previous, added, prior_supervisor):
    require(checkpoint['supervisor_identity'] == prior_supervisor and checkpoint['state'] == 'finished'
            and checkpoint['phase'] == 'retry' and checkpoint['active'] == [], 'Unexpected final checkpoint')
    require(not checkpoint['auth_paused'] and not checkpoint['spending'].get('halt_reason'),
            'Native authentication or budget hold')
    original = previous['already_started']
    twelve = set(original).union(previous['additional'])
    rows = checkpoint['rows']
    names = {r['task'] for r in rows}
    require(len(rows) == len(names) == len({r['job'] for r in rows}) == 30 and
            len(twelve) == 12 and len(added) == 13 and not twelve & added and
            twelve | added <= names, 'Task selection mismatch')
    attempts = []
    jobs = set()
    for row in rows:
        task = row['task']
        require(row['arm'] == 'hld-new' and row['stage'] == 'first', 'Unexpected arm or stage')
        if task in twelve:
            attempt = row.get('attempt_id')
            require(row['state'] in TERMINAL and isinstance(attempt, str) and len(attempt) == 32 and
                    (task not in original or original[task] == attempt), f'Prior attempt mismatch for {task}')
            attempts.append(attempt)
            jobs.add(row.get('budget_job') or row['job'])
        else:
            require(row['state'] == 'paused_by_user' and not row.get('attempt_id') and row.get('preflight_ok'),
                    f'Expected a preflighted, untouched task: {task}')
            if task in added:
                row['state'] = 'pending'
    require(len(set(attempts)) == len(jobs) == 12, 'Conflicting prior attempts or budget jobs')
    return jobs


def run():
    require(ROOT.name == CAMPAIGN and HERE.name == 'expanded25', 'Wrong campaign directory')
    sys.path.insert(0, str(ROOT))
    from storage import atomic_json, supervisor_lock
    from recovery import owned_alive, process_identity

    def stage(state, **fields):
        atomic_json(HERE / 'stage.json', dict(state=state, utc=datetime.now(timezone.utc).isoformat(), **fields))

    with (HERE / 'handoff.lock').open('a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        intent = HERE / 'resume-intent.json'
        require(not intent.exists(), 'Existing resume intent requires inspection')
        if (HERE / 'stage.json').exists():
            require(read(HERE / 'stage.json')['state'] not in ('failed', 'stopped', 'resumed'), 'Closed handoff')
        try:
            raw = (HERE / 'scope.json').read_bytes()
            scope = json.loads(raw)
            previous = read(PREVIOUS / 'scope.json')
            added = set(scope['additional'])
            require(scope['campaign'] == previous['campaign'] == CAMPAIGN and
                    len(added) == len(scope['additional']) == 13 and
                    not added.intersection(previous['already_started']) and
                    not added.intersection(previous['additional']), 'Invalid scope')
            controls(raw, scope, previous)
            key = json.loads(sys.stdin.buffer.readline(65536))['key']
            require(isinstance(key, str) and key.strip(), 'Missing launch credential')
            stage('waiting_for_previous12', handoff_identity=process_identity(os.getpid()), additional=sorted(added))
            while True:
                controls(raw, scope, previous)
                prior = read(PREVIOUS / 'stage.json')
                require(prior['state'] not in ('failed', 'stopped'), 'Prior handoff stopped')
                if prior['state'] == 'resumed':
                    previous_id = prior['supervisor_identity']
                    if not owned_alive(previous_id):
                        break
                time.sleep(3)
            with supervisor_lock(ROOT):
                controls(raw, scope, previous)
                health = read(ROOT / 'health.json')
                backup = HERE / 'admissions-before-expansion.json'
                current = read(ROOT / 'admissions.json')
                if not backup.exists():
                    require(current == health, 'Final checkpoint and health disagree')
                    atomic_json(backup, current)
                checkpoint = read(backup)
                require(checkpoint == health, 'Checkpoint changed since backup')
                prior_jobs = expand(checkpoint, previous, added, previous_id)
                require(current == health or current == checkpoint, 'Admissions changed since backup')
                with sqlite3.connect((ROOT / 'spending.sqlite').as_uri() + '?mode=ro', uri=True) as db:
                    ledger_jobs = {row[0] for row in db.execute('SELECT DISTINCT job FROM calls')}
                require(ledger_jobs <= prior_jobs, 'Ledger has admissions outside the original 12')
                controls(raw, scope, previous)
                atomic_json(ROOT / 'admissions.json', checkpoint)
                stage('expanded', additional=sorted(added))
            controls(raw, scope, previous)
            atomic_json(intent, dict(previous_supervisor=previous_id, additional=sorted(added)))
            stage('resuming', additional=sorted(added))
            controls(raw, scope, previous)
            result = subprocess.run([str(ROOT / 'venv/bin/python'), str(ROOT / 'campaign.py'), '--resume'],
                                    cwd=ROOT, input=json.dumps({'key': key}).encode() + b'\n',
                                    stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, timeout=120)
            del key
            require(result.returncode == 0, f'Native resume exited {result.returncode}')
            ack = json.loads(result.stdout.splitlines()[-1])
            require(ack.get('detached') is True and type(ack.get('pid')) is int, 'Missing native acknowledgement')
            new_id = process_identity(ack['pid'])
            require(new_id and new_id != previous_id, 'New supervisor identity unavailable')
            stage('resumed', supervisor_identity=new_id, additional=sorted(added))
        except Exception as exc:
            reason = str(exc) if type(exc) is RuntimeError else type(exc).__name__
            stopped = reason.startswith(('Stop or hold', 'Control changed', 'Scope changed', 'Prior handoff stopped'))
            stage('stopped' if stopped else 'failed', reason=reason)
            return 1
    return 0


if __name__ == '__main__':
    sys.exit(run())
