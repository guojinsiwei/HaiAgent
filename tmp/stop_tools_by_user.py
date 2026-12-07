"""Cancel only the explicitly named tools campaign; keep all records."""
import json
import os
from pathlib import Path
import signal
import sys
import time

ROOT = Path('/mnt/sdb/home/lizh639/longcli-dh-tools-output-repair2-20261008')
NO_TOOLS = Path('/mnt/sdb/home/lizh639/longcli-dh-tools-ablation40-repair1-20261008')
REASON = 'user_requested_tools_cancellation'

def read(path):
    return json.loads(path.read_text())

def owned(pid, start=None):
    if type(pid) is not int or pid < 2:
        return None
    p = Path('/proc') / str(pid)
    try:
        fields = (p / 'stat').read_text().rsplit(')', 1)[1].split()
        if fields[0] in ('Z', 'X'):
            return None
        tick = fields[19]
        if start is not None and tick != start:
            return None
        if p.stat().st_uid != os.getuid() or str(ROOT).encode() not in (p / 'cmdline').read_bytes():
            return None
        return tick
    except FileNotFoundError:
        return None

def send(pid, sig, start=None):
    tick = owned(pid, start)
    if tick is None:
        return None
    try:
        os.kill(pid, sig)
        return tick
    except ProcessLookupError:
        return None

controller = read(ROOT / 'launch.json')['pid']
controller_start = send(controller, signal.SIGSTOP)
h = read(ROOT / 'health.json')
tasks = []
for d in sorted((ROOT / 'jobs').glob('dh_1234_tools--*')):
    if (d / 'summary.json').exists() or not (d / 'health.json').exists():
        continue
    s = read(d / 'health.json')
    tick = send(s.get('pid'), signal.SIGSTOP)
    tasks.append((d, s, tick))
for d, s, tick in tasks:
    if tick is not None:
        send(s['pid'], signal.SIGKILL, tick)
if controller_start is not None:
    send(controller, signal.SIGKILL, controller_start)

sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / 'sources' / 'bestfgs-project' / 'src'))
from common import save, export_tree
from docker_environment import close_owned

pending = h.get('pending', [])
h.update(state='needs_attention', user_cancelled=True, fatal=REASON,
         active=[], pending=[], cancelled_pending=pending, updated=time.time())
save(ROOT / 'health.json', h)
receipt = dict(reason=REASON, cancelled_pending=pending, interrupted=[], errors=[],
               records_preserved=True, controller_pid=controller, time=time.time())
print(json.dumps({'paid_workers_stopped': len(tasks), 'pending_cancelled': len(pending)}), flush=True)
for d, s, tick in tasks:
    s.update(stop_reason=REASON, interrupted_by_user=True, ended=time.time(), updated=time.time())
    try:
        close_owned(d)
        s['task_processes_stopped'] = True
        archive = d / 'final-source.tar.gz'
        if (d / 'workspace').is_dir() and not archive.exists():
            s['artifact'] = export_tree(d / 'workspace', archive, source_only=True)
        s['state'] = 'awaiting_grade' if archive.exists() else 'user_cancelled'
    except Exception as error:
        s['state'] = 'user_cancelled'
        s['preservation_error'] = type(error).__name__
        receipt['errors'].append({'job': d.name, 'error_type': type(error).__name__})
    save(d / 'interruption.json', {'reason': REASON, 'time': time.time()})
    save(d / 'summary.json', s)
    save(d / 'health.json', s)
    receipt['interrupted'].append(d.name)
receipt['surviving_paid_pids'] = [s['pid'] for d, s, tick in tasks if owned(s.get('pid'), tick)]
receipt['controller_survives'] = bool(owned(controller, controller_start))
nt = read(NO_TOOLS / 'health.json')
receipt['no_tools'] = {k: nt.get(k) for k in ('state', 'updated', 'fatal')}
receipt['no_tools'].update({k: len(nt.get(k, [])) for k in ('completed', 'active', 'pending')})
save(ROOT / 'user-cancellation.json', receipt)
print(json.dumps(receipt), flush=True)
