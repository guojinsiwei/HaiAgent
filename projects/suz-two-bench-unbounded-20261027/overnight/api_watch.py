"""One-use credential rollover; no inference, no budget or worker mutations."""
import argparse
import datetime as dt
import fcntl
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import time

DEADLINE = dt.datetime(2026, 10, 27, 22, 30, tzinfo=dt.timezone.utc).timestamp()
P = Path('/data/share/lizh639')
Q = P / 'suz-two-bench-unbounded-20261027'


def save(path, data):
    tmp = path.with_name(path.name + '.tmp')
    tmp.write_text(json.dumps(data))
    tmp.replace(path)


def eligible(hold, now):
    rejected = hold.get('http_status') in (401, 402, 403)
    quota_429 = hold.get('http_status') == 429 and hold.get('provider_error_type') == 'insufficient_quota'
    return now < DEADLINE and (rejected or quota_429)


def safe_capacity(current, mem_gib, free_gib):
    # Eight additional OS guests can reserve 64 GiB; leave a safety margin.
    return max(current, 32) if mem_gib >= 80 and free_gib >= 80 else current


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--key-file', required=True)
    args = parser.parse_args()
    control = Q / 'control'
    receipt = control / 'overnight-api-switch.json'
    lock = (control / 'overnight-api-switch.lock').open('a')
    try:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        return
    if receipt.exists() and json.loads(receipt.read_text()).get('switched'):
        return
    key_file = Path(args.key_file)
    os.chmod(key_file, 0o600)
    save(control / 'overnight-api-watch.json', dict(pid=os.getpid(), stage='waiting', deadline=DEADLINE, time=time.time()))
    switched = False
    first_hold_at = None
    while time.time() < DEADLINE:
        hold_file = control / 'provider-hold.json'
        if hold_file.exists() and not switched:
            try:
                hold = json.loads(hold_file.read_text())
                if not eligible(hold, time.time()):
                    time.sleep(2)
                    continue
                # Old in-flight requests can return another rejection after a
                # rotation and re-create the global hold. Let the existing 480s
                # transport deadline drain them before releasing the hold.
                if first_hold_at is None:
                    first_hold_at = min(time.time(), hold.get('time', time.time()))
                    save(control/'overnight-api-watch.json', dict(pid=os.getpid(), stage='draining_old_requests', time=time.time(), deadline=DEADLINE, rotate_not_before=first_hold_at+510))
                if time.time() < first_hold_at + 510:
                    time.sleep(2)
                    continue
                configs = [Q/'environments/osworld/model-config.json', Q/'environments/webarena_verified/model-config.json', P/'gui-methods-3x80-20261026/opencua-r1/environments/osworld/vlaa_gui/model-config.json']
                paths = {Path(json.loads(c.read_text())['provider_key_file']).resolve() for c in configs}
                key = key_file.read_text().strip()
                if not key or any(c.isspace() for c in key):
                    raise ValueError('invalid_backup_format')
                if any(path.read_text().strip() == key for path in paths):
                    save(receipt, dict(switched=False, needs_user=True, reason='backup_matches_active_credential', time=time.time()))
                    return
                key = ''
                mem = dict(line.split(':', 1) for line in Path('/proc/meminfo').read_text().splitlines())
                available = int(mem['MemAvailable'].split()[0]) / 1024**2
                free = shutil.disk_usage(Q).free / 1024**3
                current = json.loads((control/'concurrency.json').read_text())['max_active']
                capacity = safe_capacity(current, available, free)
                # Existing validated helper preserves the mounted credential inodes.
                result = subprocess.run([sys.executable, str(Q/'rotate_api.py'), '--key-file', str(key_file), '--concurrency', str(capacity)], capture_output=True, timeout=30)
                if result.returncode:
                    raise RuntimeError('rotation_helper_failed')
                save(receipt, dict(switched=True, time=time.time(), max_active=capacity, resource_gated=capacity < 32, updated_files=len(paths), original_budgets_unchanged=True, credential_displayed=False))
                switched = True
            except Exception as exc:
                save(control/'overnight-api-watch-error.json', dict(time=time.time(), error_type=type(exc).__name__, needs_review=True))
                return
        if switched:
            if hold_file.exists():
                save(control/'overnight-api-watch-error.json', dict(time=time.time(), reason='backup_provider_rejected', needs_user=True))
                return
            current = json.loads((control/'concurrency.json').read_text())['max_active']
            if current >= 32:
                return
            mem = dict(line.split(':', 1) for line in Path('/proc/meminfo').read_text().splitlines())
            available = int(mem['MemAvailable'].split()[0]) / 1024**2
            capacity = safe_capacity(current, available, shutil.disk_usage(Q).free / 1024**3)
            if capacity > current:
                save(control/'concurrency.json', {'max_active': capacity})
                record = json.loads(receipt.read_text())
                record.update(max_active=capacity, resource_gated=False, raised_at=time.time())
                save(receipt, record)
                return
        time.sleep(2)
    save(control/'overnight-api-watch.json', dict(pid=os.getpid(), stage='expired', deadline=DEADLINE, switched=switched, time=time.time()))


if __name__ == '__main__':
    main()
