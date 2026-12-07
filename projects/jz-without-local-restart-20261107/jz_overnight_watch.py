"""Ten-minute maintenance for the pinned CPU OSWorld run, through 08:00 CST."""
import argparse
import fcntl
import json
import os
from collections import Counter
from contextlib import closing
from datetime import datetime, timezone, timedelta
from pathlib import Path
import sqlite3
import subprocess
import sys
import time


ROOT = Path('/data/share/lizh639/jz-live-validation-20261104/osworld-cpu-200-20261106')
WORK = Path(__file__).resolve().parent
LEDGER = ROOT.parent / 'osworld-online-100-20261106/budget.sqlite'
WRAPPER = ROOT.parent.parent / 'cm-live-validation-20261103/run_with_credential.py'
ARMS = ('full', 'without_local', 'without_task', 'without_collaboration')
START = datetime(2026, 11, 7, tzinfo=timezone(timedelta(hours=8))).timestamp()
DEADLINE = START + 32 * 3600
ORIGINAL_CAP = 1000
OVERNIGHT_CAP = 5000
BUDGET_STEP = 500
BUDGET_HEADROOM = 100
SHARED_STOP = 'Shared experiment or cumulative task budget cannot reserve next request'
STOP_FILES = ('USER-STOP.json', 'STOP-REQUEST.json', 'ERROR-STOP.json', 'provider-hold.json')
CRON_TAG = 'jz-osworld-overnight-20261107'


def read(path):
    return json.loads(path.read_bytes())


def state(arm):
    return read(ROOT / 'arms' / arm / 'status.json')


def processes():
    parents, busy = set(), set()
    original = {str(ROOT / name) for name in ('run_online.py', 'recover_boot.py', 'stream_runner.py')}
    runner = str(WORK / 'jz_overnight_runner.py')
    scoped = {runner, *[str(ROOT / name) for name in ('runtime/ablation/online/run.py',
              'runtime/ablation/online/evaluate.mjs', 'runtime/cli.mjs')]}
    for entry in Path('/proc').glob('[0-9]*/cmdline'):
        try:
            args = entry.read_bytes().decode(errors='replace').rstrip('\0').split('\0')
            if len(args) >= 2 and not args[1].startswith('/') and args[1].endswith(('.py', '.mjs')):
                args[1] = str((entry.parent / 'cwd' / args[1]).resolve())
        except OSError:
            continue
        if original.intersection(args):
            parents.add(int(entry.parent.name))
        for arm in ARMS:
            marker = str(ROOT / 'arms' / arm) + '/'
            if (runner in args and arm in args) or (scoped.intersection(args) and any(a.startswith(marker) for a in args)):
                busy.add(arm)
    return parents, busy


def history():
    path = WORK / 'actions.jsonl'
    if not path.exists():
        return []
    return [json.loads(line) for line in path.read_text().splitlines() if line]


def log(kind, **details):
    with (WORK / 'actions.jsonl').open('a', encoding='utf-8') as out:
        out.write(json.dumps({'time': time.time(), 'type': kind, **details}, ensure_ascii=False) + '\n')


def ledger_state(db):
    limits = dict(db.execute('SELECT name, amount FROM limits'))
    ceiling = limits['total']
    if ceiling != limits['bucket:osworld_ablation'] or not ORIGINAL_CAP <= ceiling <= OVERNIGHT_CAP:
        raise ValueError('unexpected shared budget limits')
    used = db.execute('SELECT COALESCE(SUM(charge),0) FROM calls').fetchone()[0]
    return ceiling, used


def global_budget_stop(arm, arm_state):
    if SHARED_STOP in str(arm_state.get('error', '')):
        return True
    # A drained failed attempt can carry the exact meter stop in its result.
    episodes = ROOT / 'arms' / arm / 'episodes'
    scored = {row['index'] for row in arm_state['results']}
    for path in episodes.glob('[0-9][0-9][0-9]/result.json'):
        if int(path.parent.name) not in scored:
            result = read(path)
            if any(SHARED_STOP in str(result.get(key, '')) for key in ('error', 'agent_status', 'task_end_reason')):
                return True
    return False


def raise_if_needed(reservation):
    # Existing meters keep their lower in-memory ceiling. Never kill or wait for
    # all arms: replacement runners read the new ceiling at each task boundary.
    # Start the rolling transition before old meters reach their cached ceiling.
    writer_lock = LEDGER.with_suffix(LEDGER.suffix + '.writer.lock')
    with writer_lock.open('r') as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            return
        with closing(sqlite3.connect(LEDGER.as_uri() + '?mode=rw', uri=True, timeout=5)) as db, db:
            db.execute('BEGIN IMMEDIATE')
            cap, used = ledger_state(db)
            if (cap >= OVERNIGHT_CAP or cap - used >= max(BUDGET_HEADROOM, reservation) or
                    time.time() >= DEADLINE or any((ROOT / name).exists() for name in STOP_FILES)):
                return
            new_cap = min(OVERNIGHT_CAP, cap + BUDGET_STEP)
            db.execute("UPDATE limits SET amount=? WHERE name IN ('total','bucket:osworld_ablation')", (new_cap,))
    log('shared_budget_increase', old_cap=cap, new_cap=new_cap, occupied=used,
        maximum_authorized=OVERNIGHT_CAP, reason='low headroom; per-arm rolling recovery')
    return new_cap


def recover(plan, states, parents, busy, dry_run):
    if any((ROOT / name).exists() for name in STOP_FILES):
        return {'state': 'operator_or_provider_hold'}
    with closing(sqlite3.connect(LEDGER.as_uri() + '?mode=ro', uri=True, timeout=5)) as db:
        cap, used = ledger_state(db)
    config = read(ROOT / 'base-config.json')
    reservation = (config['max_input_tokens'] * config['input_cny_per_million'] +
                   config['max_billable_output_tokens'] * config['output_cny_per_million']) / 1_000_000
    if not dry_run and cap - used < max(BUDGET_HEADROOM, reservation):
        cap = raise_if_needed(reservation) or cap
    if cap - used < reservation:
        return {'state': 'shared_budget_low', 'ceiling': cap, 'occupied': used}
    launch = read(ROOT / 'boot-recovery-launch.json')
    launches = [e for e in history() if e['type'] == 'recovery_launched']
    ready = []
    for arm, row in states.items():
        if arm in busy or row['status'] == 'completed':
            continue
        if parents:
            if parents != {launch.get('pid')} or row['status'] != 'stopped':
                continue
            drained = ROOT / 'arms' / arm / 'boot-recovery-result.json'
            if not drained.is_file() or drained.stat().st_mtime < launch['time']:
                continue
        progress = len(row['results']) + len(row.get('skips', []))
        prior = [e for e in launches if e['arm'] == arm and e['progress'] == progress]
        # An infrastructure hold in one arm must never suppress other arms.
        # Keep retrying with bounded backoff instead of permanently abandoning it.
        backoff = min(3600, 600 * 2 ** min(max(len(prior) - 2, 0), 3))
        if prior and time.time() - prior[-1]['time'] < backoff:
            continue
        ready.append(arm)
        if dry_run:
            continue
        if time.time() >= DEADLINE or any((ROOT / name).exists() for name in STOP_FILES):
            break
        cmd = [plan['python'], str(WRAPPER), plan['python'], '-u', str(WORK / 'jz_overnight_runner.py'), arm]
        with (WORK / f'{arm}-recovery.log').open('ab') as out:
            worker = subprocess.Popen(cmd, cwd=ROOT, stdin=subprocess.DEVNULL, stdout=out,
                                      stderr=subprocess.STDOUT, start_new_session=True)
        log('recovery_launched', arm=arm, progress=progress, pid=worker.pid)
    return {'state': 'ok', 'ceiling': cap, 'maximum_authorized': OVERNIGHT_CAP,
            'occupied': used, 'recovery_eligible': ready,
            'existing_dispatchers': sorted(parents), 'busy_arms': sorted(busy)}


def report(name):
    cmd = [sys.executable, '-X', 'utf8', str(WORK / 'jz_overnight_report.py'), '--root', str(ROOT), '--ledger', str(LEDGER)]
    content = subprocess.check_output(cmd, timeout=45)
    temporary = WORK / (name + '.tmp')
    temporary.write_bytes(content)
    temporary.replace(WORK / name)


def remove_schedule():
    current = subprocess.run(['/usr/bin/crontab', '-l'], capture_output=True, check=False)
    if current.returncode != 0:
        return
    tag = ('# ' + CRON_TAG).encode()
    retained = b''.join(line for line in current.stdout.splitlines(keepends=True) if not line.rstrip().endswith(tag))
    if retained != current.stdout:
        subprocess.run(['/usr/bin/crontab', '-'], input=retained, check=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--dry-run', action='store_true')
    parser.add_argument('--final', action='store_true')
    args = parser.parse_args()
    plan = read(ROOT / 'plan.json')
    auth = read(ROOT / 'authorization.json')
    if (Path(plan['shared_budget']['path']).resolve() != LEDGER.resolve() or
            plan['shared_budget']['bucket'] != 'osworld_ablation' or
            plan['episode_workers_per_arm'] != 2 or auth.get('gpu') is not False or
            auth.get('budget_cny') != ORIGINAL_CAP):
        raise ValueError('OSWorld run pin, budget bucket, CPU or concurrency mismatch')
    if args.dry_run:
        print(json.dumps(recover(plan, {arm: state(arm) for arm in ARMS}, *processes(), True)))
        return
    now = time.time()
    if args.final:
        if DEADLINE <= now < DEADLINE + 86400:
            if not (WORK / 'report-0800.md').exists():
                report('report-0800.md')
                log('final_report')
            remove_schedule()
        return
    if not START <= now < DEADLINE:
        return
    with (WORK / 'watch.lock').open('a') as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            return
        states = {}
        for arm in ARMS:
            try:
                states[arm] = state(arm)
            except (OSError, ValueError) as error:
                log('arm_inspection_error', arm=arm, error=type(error).__name__)
        outcome = recover(plan, states, *processes(), False)
        log('inspection', **outcome)
        report('latest.md')


if __name__ == '__main__':
    main()
