"""Repair-only queue admission; preserve active children, histories and caps."""
import fcntl
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import signal
import subprocess
import sys
import time

P = Path('/data/share/lizh639')
Q = P / 'suz-two-bench-unbounded-20261027'
F = P / 'gui-methods-r17-20261028/opencua-r1'
S = P / 'suz-r17-20261028'


def read(path):
    return json.loads(path.read_text())


def save(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix('.metadata-repair-tmp')
    tmp.write_text(json.dumps(value, ensure_ascii=False, indent=2))
    tmp.replace(path)


assert read(F.parent / 'validation/formal-startup.json')['passed']
assert 'CONTAINER_ENTRY_CHECK_PASSED' in (S / 'validation-r17-runtime/container-entry/log.txt').read_text()
for root in [F, S]:
    for name, want in read(root / 'release-lock.json')['files'].items():
        assert hashlib.sha256((root / name).read_bytes()).hexdigest() == want, (root, name)

descriptor = read(Q / 'dispatch-process.json')
pid = descriptor['pid']
script = Path(descriptor['script'])
assert script == Q / 'dispatch_two_bench_r17_guarded.py'
cmd = (Path('/proc') / str(pid) / 'cmdline').read_bytes().split(b'\0')
assert str(script).encode() in cmd
assert not (Q / 'STOP').exists()
(Q / 'STOP').write_text('Operator metadata repair; preserve all active children.\n')
os.kill(pid, signal.SIGTERM)  # Only the dispatcher parent, never the process group.
lock = (Q / 'dispatch.lock').open('a')
deadline = time.monotonic() + 15
while True:
    try:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        break
    except BlockingIOError:
        assert time.monotonic() < deadline, 'Dispatcher lock still held'
        time.sleep(.2)

sys.path.insert(0, str(Q))
spec = importlib.util.spec_from_file_location('dispatcher_repair', script)
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)
state = read(Q / 'queue-state.json')
jobs = read(Q / 'comparison-jobs.json')
active = [(k, row['pid'], row['start_ticks']) for k, row in state['rows'].items()
          if row['stage'] == 'running']
selected = []
history = Q / 'engineering-repair-history/r17-metadata'
for key, row in state['rows'].items():
    if row['stage'] != 'engineering_failure':
        continue
    root = row.get('execution_release')
    tail = (Q / 'logs' / (key + '.log')).read_text(errors='replace')[-5000:]
    reason = None
    if root == str(F) and 'FileNotFoundError' in tail and str(F / 'validation.json') in tail:
        reason = 'Missing formal startup validation metadata; failed before method service'
    if root == str(S) and 'AssertionError: python/actions.py' in tail:
        reason = 'Nested Web source manifest retained old adapter hashes; failed before solver'
    if not reason:
        continue
    job = jobs[int(key)]
    output = (F / 'environments' / job['benchmark'] / job['method'] / 'runs' / job['method'] / job['task']
              if root == str(F) else S / 'environments' / job['benchmark'] / 'runs/suz' / job['task'])
    ledger = output / 'cost-ledger.jsonl'
    # These two exact startup failures precede paid inference. Do not admit an unrelated failure.
    assert not ledger.exists() or not ledger.read_text().strip(), (key, 'Unexpected paid work')
    save(history / (key + '.json'), dict(time=time.time(), row=row.copy(), reason=reason,
         output=str(output), original_history_preserved=True, task_hints=False,
         cumulative_budget_unchanged=True))
    for field in ['pid', 'start_ticks', 'started', 'finished', 'score', 'error', 'status']:
        row.pop(field, None)
    row.update(stage='pending', metadata_repair_admitted=True, metadata_repair_reason=reason)
    selected.append(key)
assert selected, 'No exact metadata failures eligible'
save(Q / 'queue-state.json', state)
alive = sum(module.identity(child) == ticks for _, child, ticks in active)
(Q / 'STOP').unlink()
fcntl.flock(lock, fcntl.LOCK_UN)
lock.close()
env = dict(os.environ, CUDA_VISIBLE_DEVICES='', NVIDIA_VISIBLE_DEVICES='void')
log = (Q / 'dispatch-r17-guarded.log').open('a')
proc = subprocess.Popen([str(module.PY), '-u', str(script)], cwd=Q, env=env,
                        stdout=log, stderr=log, start_new_session=True)
save(Q / 'dispatch-process.json', dict(pid=proc.pid, script=str(script), time=time.time(),
     parallel=32, active_jobs_preserved=alive, engineering_revision='r17-metadata',
     network_overlay='private-ipam-r7'))
receipt = dict(completed=True, selected=selected, active_before=len(active),
               live_children_preserved=alive, scheduler_pid=proc.pid, time=time.time(),
               max_active=32, original_budgets_unchanged=True, model_diagnostic_calls=0,
               cpu_only=True, no_gpt_automation=True)
save(Q / 'control/r17-metadata-readmission.json', receipt)
print(json.dumps(receipt))
