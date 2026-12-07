"""Offline behavioral probes of submitted functions; no Kafka, HTTP, or models.

Extracts reviewed function definitions only, avoiding module startup/import side effects.
Fake consumer advances its local position on poll, as a Kafka consumer does.
These probes establish defects, not the unique cause of the historical verifier failure.
"""
import ast
import json
import pathlib
import types

ROOT = pathlib.Path(__file__).resolve().parent
SOURCE = ROOT / 'trials/first-01-kz-dsh-payments-pipeline-fix/artifacts/app/src/worker/worker.py'
names = {'apply_transaction', 'decode_record', '_live_ready', 'drain'}
tree = ast.parse(SOURCE.read_text())
module = ast.Module(body=[ast.ImportFrom(module='__future__', names=[ast.alias(name='annotations')], level=0)] + [n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name in names], type_ignores=[])
code = compile(ast.fix_missing_locations(module), str(SOURCE), 'exec')

class Message:
    def partition(self): return 0
    def offset(self): return 10
    def error(self): return None
    def value(self): return json.dumps(dict(user_id='u', transaction_id='t', type='debit', amount=100)).encode()

class Consumer:
    def __init__(self): self.queue = [Message()]
    def poll(self, timeout=0): return self.queue.pop(0) if self.queue else None

def environment():
    state = dict(json=json, balances={}, processed=set(), _recovery=None, recovered=set(), _running=True,
                 LIVE_POLL_TIMEOUT_SECONDS=0, ensure_checkpoint_loaded=lambda: None,
                 record_applied=lambda *args: True, _log_failure=lambda *args: None,
                 log=types.SimpleNamespace(error=lambda *args: None))
    calls = []
    state['post_overdraft'] = lambda *args: calls.append(args[2])
    exec(code, state)
    return state, calls

results = []
s, calls = environment()
c = Consumer()
s['_recovery'] = object()
s['drain'](c, None, {})
s['_recovery'] = None
out = s['drain'](c, None, {})
assert not calls and not s['processed'] and not c.queue
results.append(dict(probe='live_message_polled_during_recovery', notification_count=len(calls), remaining_messages=len(c.queue), processed=list(s['processed']), defect_reproduced=True))

s, calls = environment()
attempts = []
def fail_once(*args):
    attempts.append(args[2])
    if len(attempts) == 1: raise RuntimeError('simulated HTTP failure')
    calls.append(args[2])
s['post_overdraft'] = fail_once
s['drain'](Consumer(), None, {})
out = s['drain'](Consumer(), None, {})  # explicitly grant redelivery
assert len(attempts) == 1 and not calls and out == {0: 11}
results.append(dict(probe='failed_callback_then_explicit_redelivery', http_attempts=len(attempts), successful_notifications=len(calls), offsets_claimed_safe=out, defect_reproduced=True))

s, calls = environment()
s['record_applied'] = lambda *args: False
out = s['drain'](Consumer(), None, {})
assert out == {0: 11}
results.append(dict(probe='checkpoint_failure', offsets_claimed_safe=out, defect_reproduced=True))
report = dict(model_calls=0, network_calls=0, scope='isolated submitted functions with controlled dependencies; not an official rerun', probes=results)
(ROOT / 'payments-offline-probes.json').write_text(json.dumps(report, indent=2) + '\n')
print(json.dumps(report, indent=2))
