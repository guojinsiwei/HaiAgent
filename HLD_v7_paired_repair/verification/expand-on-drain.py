"""Supersede the waiting 12-task handoff and admit 17 pending tasks after the first eight."""
import fcntl
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time


HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
PREV = ROOT / 'reduced12'
digest = lambda raw: hashlib.sha256(raw).hexdigest()


def publish(path, data):
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as temp:
        try:
            temp.write(data)
            temp.flush()
            os.fsync(temp.fileno())
            os.link(temp.name, path)
            fd = os.open(path.parent, os.O_RDONLY | os.O_DIRECTORY)
            try:
                os.fsync(fd)
            finally:
                os.close(fd)
        finally:
            os.unlink(temp.name)


def run():
    source = PREV / 'resume-reduced.py'
    if digest(source.read_bytes()) != '6896cf7119f4a85cffaab889fbfc6085e4d353752c8d258758e5d8536ef355a0':
        raise RuntimeError('Unexpected reduced12 source')
    spec = importlib.util.spec_from_file_location('previous_handoff', source)
    old = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(old)
    check, read = old.require, old.read
    check(HERE.name == 'expanded25' and ROOT.name == old.CAMPAIGN, 'Wrong campaign')
    sys.path.insert(0, str(ROOT))
    from recovery import owned_alive, process_identity
    from storage import atomic_json, supervisor_lock

    def report(state, **fields):
        atomic_json(HERE / 'stage.json', dict(state=state, utc=old.now(),
                    handoff_identity=process_identity(os.getpid()), **fields))

    with (HERE / 'handoff.lock').open('a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        check(not (HERE / 'resume-intent.json').exists(), 'Resume intent already exists')
        scope_path = HERE / 'scope.json'
        raw = scope_path.read_bytes()
        scope = json.loads(raw)
        prev_raw = (PREV / 'scope.json').read_bytes()
        prior = json.loads(prev_raw)
        original = prior['supervisor_identity']
        added = set(scope['additional'])
        four = set(prior['additional'])
        eight = prior['already_started']
        check(scope['campaign'] == prior['campaign'] == ROOT.name and
              digest(prev_raw) == scope['reduced_scope_sha256'] and
              len(added) == len(scope['additional']) == 13 and four == old.ADDITIONAL and
              added.isdisjoint(set(eight) | four) and len(eight) == 8, 'Invalid expansion scope')
        selected = set(eight) | four | added
        stop = PREV / 'STOP'
        notice = ('Superseded by expanded25 ' + digest(raw) + '\n').encode()
        intent = HERE / 'resume-intent.json'
        backup = HERE / 'admissions-before-expansion.json'

        def controls():
            check(scope_path.read_bytes() == raw and (PREV / 'scope.json').read_bytes() == prev_raw,
                  'Scope changed')
            control = (ROOT / 'control.json').read_bytes()
            check(digest(control) == prior['control_sha256'] and json.loads(control).get('command') == 'drain'
                  and json.loads(control).get('supervisor_identity') == original, 'Control changed')
            for folder in (ROOT, HERE, PREV):
                for name in ('STOP', 'USER_STOP', 'USER-STOP', 'PAID_START_HOLD'):
                    f = folder / name
                    if f == stop and f.exists() and f.read_bytes() == notice:
                        continue
                    check(not f.exists(), 'New stop or hold at ' + str(f))

        def validate_rows(snapshot):
            rows = snapshot['rows']
            check(len(rows) == len({x['task'] for x in rows}) == len({x['job'] for x in rows}) == 30 and
                  selected <= {x['task'] for x in rows}, 'Unexpected task set')
            paid = {x['task']: x['attempt_id'] for x in rows if x.get('attempt_id')}
            check(paid == eight and all(x['arm'] == 'hld-new' and x['stage'] == 'first' and
                  x.get('preflight_ok') for x in rows), 'Paid attempts or preflight mismatch')
            check(not snapshot.get('auth_paused') and not snapshot['spending'].get('halt_reason'),
                  'Native authentication or budget hold')
            old.verify_ledger(snapshot, prior)

        try:
            controls()
            key = json.loads(sys.stdin.buffer.readline(65536))['key']
            check(isinstance(key, str) and bool(key.strip()), 'Missing credential')
            if not stop.exists():
                stage = read(PREV / 'stage.json')
                health = read(ROOT / 'health.json')
                if not (stage['state'] == 'waiting_for_drain' and stage['original'] == original and
                        owned_alive(stage['handoff_identity']) and owned_alive(original) and
                        health['state'] == 'draining' and health['supervisor_identity'] == original and health['active']):
                    report('not_taken', reason='Previous handoff is past the early expansion window')
                    return 2
                validate_rows(health)
                # The previous helper explicitly checks its own STOP while waiting and before admission.
                # Every solver listens only to the campaign's native control, which is left untouched.
                controls()
                publish(stop, notice)
            report('taking_over')
            with (PREV / 'handoff.lock').open('a') as previous_lock:
                while True:
                    controls()
                    try:
                        fcntl.flock(previous_lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
                        break
                    except BlockingIOError:
                        time.sleep(1)
                stage = read(PREV / 'stage.json')
                if stage['state'] == 'resumed':
                    check(stop.read_bytes() == notice, 'Stop marker changed')
                    stop.unlink()
                    report('not_taken', reason='Previous handoff already resumed')
                    return 2
                check(stage.get('state') == 'stopped' and stage.get('reason') == 'New stop or hold at reduced12/STOP',
                      'Previous handoff did not acknowledge takeover')
                report('waiting_for_drain', previous='superseded', remaining=sorted(four | added))
                while owned_alive(original):
                    controls()
                    time.sleep(3)
                controls()
                with supervisor_lock(ROOT):
                    health = read(ROOT / 'health.json')
                    check(health['state'] == 'drained' and not health['active'] and
                          health['supervisor_identity'] == original, 'Original supervisor did not drain')
                    current = (ROOT / 'admissions.json').read_bytes()
                    prior_backup = PREV / 'admissions-before-reduction.json'
                    src = (backup.read_bytes() if backup.exists() else
                           prior_backup.read_bytes() if prior_backup.exists() else current)
                    checkpoint = json.loads(src)
                    validate_rows(checkpoint)
                    # The native reduced12 validator proves the original eight terminal and the other 22 pending.
                    old.restricted_checkpoint(checkpoint, prior)
                    previous_view = json.loads(json.dumps(checkpoint))
                    for row in checkpoint['rows']:
                        if row['task'] in added:
                            check(row['state'] == 'paused_by_user', 'New task was already active')
                            row['state'] = 'pending'
                    check(current == src or json.loads(current) in (previous_view, checkpoint), 'Independent changes')
                    check(sum(r['state'] == 'paused_by_user' for r in checkpoint['rows']) == 5, 'Incorrect exclusion count')
                    controls()
                    if not backup.exists():
                        publish(backup, src)
                    atomic_json(ROOT / 'admissions.json', checkpoint)
                    check(read(ROOT / 'admissions.json') == checkpoint, 'Checkpoint write failed')
                controls()
                publish(intent, json.dumps(dict(utc=old.now(), remaining=sorted(four | added))).encode())
                report('resuming')
                controls()
                p = subprocess.run([str(ROOT / 'venv/bin/python'), str(ROOT / 'campaign.py'), '--resume'],
                                   cwd=ROOT, input=json.dumps({'key': key}).encode() + b'\n',
                                   stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, timeout=120)
                check(p.returncode == 0, 'Native resume failed')
                ack = json.loads(p.stdout.splitlines()[-1])
                check(ack.get('detached') is True and type(ack.get('pid')) is int, 'Missing native acknowledgement')
                ident = process_identity(ack['pid'])
                check(ident and ident != original, 'New supervisor missing')
                report('resumed', supervisor_identity=ident, remaining=sorted(four | added))
            return 0
        except Exception as exc:
            reason = str(exc) if type(exc) is RuntimeError else type(exc).__name__
            report('stopped' if reason.startswith(('New stop', 'Scope changed', 'Control changed')) else 'failed',
                   reason=reason)
            return 1


if __name__ == '__main__':
    sys.exit(run())
