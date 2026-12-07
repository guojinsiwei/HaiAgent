"""Stop only the user's frozen v2 experiment and its guard, preserving artifacts."""
import json
import os
from pathlib import Path
import signal
import subprocess
import sys
import time

index = int(sys.argv[1])
assert os.uname().nodename == ('lizh639-aa91', 'lizh639-8e64')[index]
root = '/mnt/lizh639/bestfgs-runs/swe100-paired-v2'
project = '/mnt/lizh639/BestFGS-compare-v4'
guard = '/mnt/lizh639/notebook-tools/paired_health_guard.py'

def inventory():
    rows = {}
    for p in Path('/proc').iterdir():
        if not p.name.isdigit():
            continue
        try:
            argv = (p / 'cmdline').read_bytes().decode(errors='replace').split('\0')
            stat = (p / 'stat').read_text().rsplit(')', 1)[1].split()
            rows[int(p.name)] = (int(stat[1]), argv, stat[19])
        except (OSError, IndexError):
            pass
    return rows

def target(argv):
    if not argv or 'python' not in Path(argv[0]).name:
        return False
    if guard in argv and str(index) in argv:
        return True
    return any(a == project + '/run_comparison.py' or a == project + '/run_notebook.py'
               or a in ('bestfgs', 'bestfgs.raw_baseline') for a in argv) and any(
                   a == root or a.startswith(root + '/') for a in argv)

def send(pid, sig, identity):
    now = inventory().get(pid)
    if now and now[2] == identity:
        try:
            os.kill(pid, sig)
        except ProcessLookupError:
            pass

rows = inventory()
roots = {p for p, row in rows.items() if target(row[1])}
# Freeze the launchers before collecting descendants, so no next task can start.
for p in roots:
    send(p, signal.SIGSTOP, rows[p][2])
rows = inventory()
selected = set(roots)
while True:
    expanded = selected | {p for p, row in rows.items() if row[0] in selected}
    if expanded == selected:
        break
    selected = expanded
for p in selected:
    if p in rows:
        send(p, signal.SIGTERM, rows[p][2])
        send(p, signal.SIGCONT, rows[p][2])
time.sleep(3)
for p in selected:
    if p in rows:
        send(p, signal.SIGKILL, rows[p][2])
tmux = '/mnt/lizh639/envs/bestfgs/bin/tmux'
for socket, session in [('bestfgs-health-v1', f'guard-{index}'), ('bestfgs-paired-v2', f'worker-{index}')]:
    subprocess.run([tmux, '-L', socket, 'kill-session', '-t', session], capture_output=True)
remaining = [p for p, row in inventory().items() if target(row[1])]
record = {'host': os.uname().nodename, 'index': index, 'stopped_pids': sorted(selected),
          'remaining': remaining, 'reason': 'user_requested_interface_upgrade_and_fresh_restart',
          'time': time.time(), 'results_preserved': True}
Path(root, 'health', f'manual-stop-{index}.json').write_text(json.dumps(record, indent=2))
print(json.dumps(record))
assert not remaining
