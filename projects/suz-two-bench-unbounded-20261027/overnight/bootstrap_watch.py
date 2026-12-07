"""Finite local reconnect/bootstrap. No model calls and no credentials in output."""
import datetime as dt
import json
import os
from pathlib import Path
import subprocess
import time

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
KEY = ROOT / '.runtime-secrets/taotoken-backup-20261028.key'
SSH_KEY = 'C:/Users/54177/.ssh/cubestudio_notebook'
HOST = 'lizh639@172.16.156.27'
BASE = '/data/share/lizh639'
Q = BASE + '/suz-two-bench-unbounded-20261027'
SECRET = BASE + '/.runtime-secrets/taotoken-backup-20261028.key'
DEADLINE = dt.datetime(2026, 10, 27, 22, 30, tzinfo=dt.timezone.utc).timestamp()
OPTS = ['-i', SSH_KEY, '-o', 'BatchMode=yes', '-o', 'ConnectTimeout=10', '-o', 'ConnectionAttempts=1']


def run(argv, timeout=30):
    return subprocess.run(argv, capture_output=True, timeout=timeout, creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))


def status(**fields):
    tmp = HERE/'bootstrap-status.tmp'
    tmp.write_text(json.dumps(dict(time=time.time(), **fields)), encoding='utf-8')
    tmp.replace(HERE/'bootstrap-status.json')


def main():
    (HERE/'bootstrap.pid').write_text(str(os.getpid()), encoding='ascii')
    if not KEY.is_file():
        status(stage='missing_backup', needs_user=True)
        return
    attempts = 0
    while time.time() < DEADLINE:
        attempts += 1
        try:
            probe = run(['ssh.exe', *OPTS, HOST, 'test -d ' + Q + ' && mkdir -p ' + BASE + '/.runtime-secrets && chmod 700 ' + BASE + '/.runtime-secrets'])
            if probe.returncode:
                status(stage='ssh_unreachable', attempts=attempts)
                time.sleep(60)
                continue
            # Existing activated interpreter; do not download/install any runtime.
            python = BASE + '/opencua-baseline-516-20261026/osworld-repair2/.venv/bin/python'
            for source, destination in [(HERE/'api_watch.py', Q+'/overnight_api_watch.py'), (KEY, SECRET)]:
                copied = run(['scp.exe', *OPTS, str(source), HOST+':'+destination], timeout=45)
                if copied.returncode:
                    raise RuntimeError('secure_copy_failed')
            command = ('chmod 600 ' + SECRET + ' && nohup ' + python + ' ' + Q + '/overnight_api_watch.py --key-file ' + SECRET + ' >' + Q + '/control/overnight-api-watch.log 2>&1 < /dev/null &')
            launched_at = time.time()
            launch = run(['ssh.exe', *OPTS, HOST, command])
            if launch.returncode:
                raise RuntimeError('launch_failed')
            verify = run(['ssh.exe', *OPTS, HOST, 'cat ' + Q+'/control/overnight-api-watch.json; cat '+Q+'/control/overnight-api-switch.json 2>/dev/null; cat '+Q+'/status.json'])
            if verify.returncode not in (0, 1):
                raise RuntimeError('verification_failed')
            # Only sanitized receipts and aggregate queue status, no secret files.
            (HERE/'remote-verified.txt').write_bytes(verify.stdout)
            first = json.loads(verify.stdout.decode('utf-8').splitlines()[0])
            if first.get('time', 0) < launched_at - 5 or first.get('stage') not in ('waiting', 'draining_old_requests'):
                raise RuntimeError('watcher_not_verified')
            status(stage='deployed', attempts=attempts, remote_key_protected=True, no_model_calls=True)
            return
        except Exception as exc:
            status(stage='retrying', attempts=attempts, error_type=type(exc).__name__)
            time.sleep(60)
    status(stage='expired', attempts=attempts)


if __name__ == '__main__':
    main()
