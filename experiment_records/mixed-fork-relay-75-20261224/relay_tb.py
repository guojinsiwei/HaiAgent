"""One metered RelayCore POST per send. Caller owns concurrency and retry policy."""
import contextlib
import importlib.util
import json
import os
from pathlib import Path
import stat
import time
import uuid

from infra_tb import bill, log, now, peak, read, redact, route, serial, sha

B = Path(__file__).resolve().parent
ROOT = B.parent
MODEL = 'deepseek-v4.1-flash-1214'
GROUP = 'LOCAL_RELAY_GROUP'
RATES = (.28, 1.12, .0056)
TEMPS = {'high': 1.2, 'delta_v4': 1.0, 'rb': .8}
CHAT = '/v1/chat/completions'


class RelayError(RuntimeError):
    pass


def _check(ok, reason):
    if not ok:
        raise RelayError(reason)


def _parser():
    # Use only the SSE decoder from R2, never its official endpoint/client.
    path = ROOT / 'dsh-v4-rs200-official-20261223-r2' / 'sse_merge.py'
    for p, digest in (
        (path, '810e924dc4f8610606bf1586c0f41fd9d1a0ee6dc6cc37e231506ec1c8abb2b8'),
        (Path(route.__file__), '0eac1462ca77273ce90b0f4a425a431fdc47ac071aaa91f3fc8808102fb92d30'),
    ):
        _check(sha(p.read_bytes()) == digest, 'transport drift: '+p.name)
    spec = importlib.util.spec_from_file_location('tb_sse', path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module.receive


receive = _parser()


def _ready():
    _check(not any((d/m).exists() for d in (B, ROOT) for m in
                   ('HOLD', 'DRAIN', 'STOP', 'USER-STOP', 'PAID_START_HOLD')), 'campaign held')


def _token():
    # Use the same owner-only binding as the preceding 1214 rollout.
    a = read(ROOT / 'rollout-single-1214-20261222' / 'binding.json')
    _check(a['plan'] == '43fca202ef3769dc0599df53f458eeeaaf10c007e468dc52b3eb8d247b6780be'
           and a['group'] == GROUP and a['suffix'] == 'LOCAL_KEY_SUFFIX', 'credential binding')
    home = Path('/EXAMPLE_HOME/.config/example-credentials')
    _check(Path.home()==home.parents[1] and a['file']=='LOCAL_RELAY_CREDENTIAL','example-host only')
    p = home / a['file']
    _check(p.parent == home and p.resolve() == p, 'credential scope')
    with os.fdopen(os.open(p, os.O_RDONLY | os.O_NOFOLLOW), 'r') as f:
        s = os.fstat(f.fileno())
        _check(stat.S_ISREG(s.st_mode) and s.st_uid == os.getuid() and not s.st_mode & 0o077,
               'credential permissions')
        key = f.read(200).strip()
    _check(key.startswith('sk-') and key.endswith(a['suffix']), 'credential mismatch')
    return key


def _account(row):
    u = row['usage']
    n, o = u.get('prompt_tokens'), u.get('completion_tokens')
    hit = u.get('prompt_cache_hit_tokens')
    if hit is None:
        hit = (u.get('prompt_tokens_details') or {}).get('cached_tokens', 0) or 0
    _check(all(type(x) is int and x >= 0 for x in (n, o, hit)) and n and hit <= n
           and u.get('total_tokens', n+o) == n+o and o <= row['max_tokens'], 'invalid usage')
    row.update(tokens=n+o, charge=bill(RATES, dict(prompt=n, completion=o, cache=hit),
                                      row['price_window']), unknown=False)


def _decode(resp, row, start, deadline, payload):
    decision = None
    try:
        x = receive(resp, row, start, deadline)
    except ValueError as exc:
        # Only a complete, attributed stream can produce a rejected decision.
        kind = str(exc)
        if (kind == 'missing usage' and row.get('finish_reason') == 'stop'
                and 'first_content_s' not in row and (row.get('usage') or {}).get('completion_tokens') == 0):
            kind = 'empty completion'
        if kind not in ('invalid tool arguments', 'empty completion', 'incomplete tool identity'):
            raise
        decision = 'invalid tool' if kind == 'incomplete tool identity' else kind
        x = {}
    finally:
        if resp.status == 200 and row.get('done') and row.get('usage'):
            _account(row)
    if resp.status != 200:
        raise RelayError('HTTP '+str(resp.status)+' '+str((x.get('error') or {}).get('message', ''))[:180])
    _check(row.get('done') and row.get('completion_id') and row.get('tokens'), 'incomplete receipt')
    _check(row['returned'] == MODEL, 'model mismatch')
    _check(row.get('echo') is None or abs(float(row['echo'])-row['temperature']) < .0001,
           'temperature mismatch')
    rt = (row['usage'].get('completion_tokens_details') or {}).get('reasoning_tokens')
    row.update(reasoning_tokens=rt, reasoning_present=bool(rt or row.get('reasoning_bytes')))
    _check(not row['reasoning_present'], 'thinking on')
    finish = row['finish_reason']
    if not decision:
        message = x['choices'][0]['message']
        calls = message.get('tool_calls') or []
        names = {t['function']['name'] for t in payload.get('tools') or []}
        if finish == 'length':
            decision = 'output_limit'
        elif row.get('tool_json_error'):
            decision = 'invalid_tool_json'
        elif any(c['function']['name'] not in names for c in calls):
            decision = 'invalid tool'
        else:
            row['toolnames'] = [c['function']['name'] for c in calls]
    if decision:
        row.update(decision_error=decision, toolnames=[])
        x = dict(id=row['completion_id'], model=MODEL, usage=row['usage'], decision_error=decision,
                 choices=[dict(index=0, finish_reason=finish,
                               message=dict(role='assistant', content='', tool_calls=[]))])
    row['reply_sha'] = sha(serial(x))
    return x


def send(payload, job, role):
    """Send one real request. Return a completion with optional decision_error, or raise RelayError."""
    _ready()
    job = job if isinstance(job, dict) else dict(id=str(job))
    folder = Path(job.get('folder', B))
    if not folder.is_absolute():
        folder = B / folder
    folder = folder.resolve()
    _check(B == folder or B in folder.parents, 'log scope')
    journal = folder/'physical.jsonl'
    t, limit = payload['temperature'], payload['max_tokens']
    _check(type(limit) is int and 0 < limit <= 16384 and type(t) in (float, int)
           and 0 <= t <= 2 and payload.get('model', MODEL) == MODEL, 'request profile')
    body = dict(model=MODEL, messages=payload['messages'], temperature=t, max_tokens=limit,
                stream=True, stream_options={'include_usage': True}, thinking={'type': 'disabled'},
                reasoning_effort='none')
    for k in ('tools', 'tool_choice', 'response_format'):
        if payload.get(k):
            body[k] = payload[k]
    data = serial(body)
    _check(len(data) <= 750000, 'oversize body')
    trace = {k: job[k] for k in ('plan', 'task', 'arm', 'point', 'repeat', 'attempt', 'phase',
                                 'turn', 'step', 'physical', 'logical', 'retry', 'trial') if k in job}
    factor = peak()
    row = dict(trace, experiment=B.name, benchmark=job.get('benchmark','mixed'), job=job.get('id', job.get('task')),
               uid=uuid.uuid4().hex, role=role, started=now(), provider='RelayCore', group=GROUP,
               endpoint='https://'+route.HOST+CHAT, requested=MODEL, returned=None, version=None,
               snapshot=None, fingerprint=None, request_id=None, stream=True, temperature=t, echo=None,
               thinking='disabled', reasoning_effort='none', max_tokens=limit, body_sha=sha(data),
               price_window=factor, posted=False,
               reserve=(max(128000, len(data)+4096)*RATES[0]+limit*RATES[1])*factor/1e6)
    secret = None
    err = None
    deadline = job.get('deadline')
    try:
        con, proof = route.connect(path=CHAT)
        with contextlib.closing(con):
            _check(proof['peer'] == con.sock.getpeername()[0] and proof['fallback'] is False
                   and not con.auto_open and len(proof['origins']) == 2, 'unexpected CDN')
            row.update(route=proof)
            _check(deadline is None or deadline > time.monotonic(), 'wall')
            con.sock.settimeout(235 if deadline is None else min(235, max(1, deadline-time.monotonic())))
            secret = _token()
            _ready()
            log(journal, dict(row, event='start'))
            row['posted'] = True
            start = time.monotonic()
            con.request('POST', CHAT, data, {'Content-Type': 'application/json',
                        'Accept': 'text/event-stream', 'Authorization': 'Bearer '+secret,
                        'Connection': 'close', 'X-Client-Request-Id': row['uid']})
            resp = con.getresponse()
            row.update(http=resp.status, request_id=(resp.getheader('x-request-id') or
                       resp.getheader('request-id') or resp.getheader('x-ds-request-id') or
                       resp.getheader('x-ds-trace-id')))
            _check(not resp.getheader('cf-ray'), 'unexpected CDN')
            return _decode(resp, row, start, deadline, body)
    except Exception as exc:
        err = redact(str(exc).replace(secret or 'not-a-key', '[redacted]')) or type(exc).__name__
        row.update(error=err)
        raise RelayError(err) from None
    finally:
        if 'charge' not in row:
            row.update(unknown=row['posted'], charge=row['reserve'] if row['posted'] else 0)
        row.update(finished=now(), event='error' if err else 'ok')
        log(journal, row)


def complete(messages, temperature, max_tokens, job, role):
    x = send(dict(messages=messages, temperature=temperature, max_tokens=max_tokens), job, role)
    _check(not x.get('decision_error'), x.get('decision_error'))
    return x['choices'][0]['message']['content']


def probe():
    for arm, t in TEMPS.items():
        task = dict(id='tool-probe-'+arm, task='synthetic-tool-check', phase='preflight',
                    arm=arm, attempt=1, physical=1, folder='preflight')
        x = send(dict(temperature=t, max_tokens=128, messages=[dict(role='user',
                     content='Call the check tool exactly once with no arguments.')],
                     tools=[dict(type='function', function=dict(name='check', description='Check wiring',
                         parameters=dict(type='object', properties={}))) ]), task, 'tool_check')
        calls = x['choices'][0]['message'].get('tool_calls') or []
        _check(len(calls) == 1 and calls[0]['function']['name'] == 'check'
               and json.loads(calls[0]['function']['arguments']) == {}, 'probe failed: '+arm)
        print(json.dumps(dict(arm=arm, sent=t, echo=x.get('temperature'), model=x['model'],
                              usage=x['usage'], ok=True)), flush=True)


if __name__ == '__main__':
    os.umask(0o077)
    probe()
