"""Official DeepSeek, per-request route and usage ledger. Credential never enters a container."""
from pathlib import Path as P
import contextlib, datetime, json, os, re, stat, time, uuid
import official_route as route
from collections import Counter
from settings200 import CFG, RATES, TEMPS, AUX, FINGERPRINT
from sse_merge import receive
from infra_tb import serial, sha, log, redact, now, bill
H=P(__file__).resolve().parent
CHAT=route.PATH
def held():
    return any((d/m).exists() for d in (H,H.parent) for m in ('HOLD','STOP','DRAIN','USER-STOP','PAID_START_HOLD'))

def token(group):
    if group != CFG['group'] or held():raise RuntimeError('wrong group or stopped')
    path=P.home()/'.config/example-credentials/LOCAL_PROVIDER_CREDENTIAL'
    if path.resolve()!=path:raise RuntimeError('credential scope')
    with os.fdopen(os.open(path,os.O_RDONLY|os.O_NOFOLLOW),'rb') as f:
        st=os.fstat(f.fileno())
        if not stat.S_ISREG(st.st_mode) or st.st_uid!=os.getuid() or st.st_mode&0o077:
            raise RuntimeError('credential mode')
        v=f.read(200).strip()
    if not re.fullmatch(rb'sk-[A-Za-z0-9_-]{24,128}',v):raise RuntimeError('credential format')
    return v.decode('ascii')

def peak():
    z=datetime.datetime.now(datetime.timezone(datetime.timedelta(hours=8)))
    return 2 if z.weekday()<5 and (9<=z.hour<12 or 14<=z.hour<18) else 1

# Use the same mixed-script screening rule as the earlier trace audit.
_SCRIPTS = tuple(re.compile(s) for s in (
    r'[A-Za-z]', r'[\u3040-\u30ff]', r'[\u4e00-\u9fff]', r'[\u0400-\u04ff]',
    r'[\uac00-\ud7a3]', r'[\u0900-\u097f]', r'[\u0600-\u06ff]', r'[\u0e00-\u0e7f]'))


def output_stats(text):
    count = sum(len(p.findall(text)) >= 3 for p in _SCRIPTS)
    words = text.split()
    phrases = Counter(zip(words, words[1:], words[2:], words[3:]))
    return dict(chars=len(text), bytes=len(text.encode()), scripts=count,
                mixed_scripts=len(text) >= 300 and count >= 4,
                max_4gram_count=max(phrases.values(), default=0))


def account(row):
    u = row.get('usage') or {}
    if not isinstance(u, dict):
        raise ValueError('usage')
    n, o = u.get('prompt_tokens'), u.get('completion_tokens')
    cache = u.get('prompt_cache_hit_tokens')
    if cache is None:
        cache = (u.get('prompt_tokens_details') or {}).get('cached_tokens') or 0
    if (not all(type(v) is int and v >= 0 for v in (n, o, cache)) or not n or not o
            or cache > n or u.get('total_tokens', n+o) != n+o):
        raise ValueError('usage')
    stat = dict(prompt=n, completion=o, cache=cache)
    row.update(tokens=n+o, charge=bill(RATES, stat, row['price_window']), unknown=False)
    return dict(prompt_tokens=n, completion_tokens=o, total_tokens=n+o,
                prompt_tokens_details=dict(cached_tokens=cache))


def decode(resp, row, start, deadline, payload, cfg):
    # receive records version, fingerprint and usage even on malformed tools.
    try:
        x = receive(resp, row, start, deadline)
    finally:
        # Account before checking termination. Never trust an incomplete stream.
        if resp.status == 200 and row.get('done') and row.get('usage'):
            usage = account(row)
    if resp.status != 200:
        raise ValueError('HTTP '+str(resp.status)+' '+str((x.get('error') or {}).get('message',''))[:180])
    if not row.get('done') or 'tokens' not in row:
        raise ValueError('usage')
    if row.get('returned') != cfg['model'] or row.get('fingerprint') != FINGERPRINT:
        raise ValueError('model mismatch')
    if row.get('echo') is not None and abs(float(row['echo'])-payload['temperature']) > .0001:
        raise ValueError('temperature mismatch')
    ch = x['choices'][0]
    m = ch['message']
    text, calls = m.get('content') or '', m.get('tool_calls') or []
    finish = ch['finish_reason']
    row.update(finish_reason=finish, output_stats=output_stats(
        '\n'.join([text]+[c['function']['arguments'] for c in calls])))
    rt = (row['usage'].get('completion_tokens_details') or {}).get('reasoning_tokens')
    trace = m.get('reasoning_content') or m.get('reasoning') or row.get('reasoning_bytes')
    row.update(reasoning_tokens=rt, reasoning_present=bool(trace or rt), reasoning_field=bool(trace))
    if rt is not None and (type(rt) is not int or not 0 <= rt <= usage['completion_tokens']):
        raise ValueError('invalid reasoning counters')
    if (trace or rt) and not cfg.get('account_reasoning'):
        raise ValueError('thinking on')
    if usage['completion_tokens'] > payload['max_tokens']:
        raise ValueError('unexplained output')
    if row.get('tool_json_error'):
        allowed={t['function']['name'] for t in payload.get('tools',[])}
        if not all(n in allowed for n in row['invalid_call_names']):raise ValueError('invalid tool')
        raise ValueError('invalid_tool_json')
    if finish == 'length':
        raise ValueError('output_limit')
    if finish not in ('stop','tool_calls') or not (text.strip() or calls):
        raise ValueError('not completed')
    allowed = {t['function']['name'] for t in payload.get('tools', [])}
    seen = set()
    for c in calls:
        f = c['function']
        if (not c.get('id') or c['id'] in seen or f['name'] not in allowed
                or not isinstance(json.loads(f['arguments']), dict)):
            raise ValueError('invalid tool')
        seen.add(c['id'])
    result = dict(id=x['id'], model=cfg['model'], content=text, calls=calls, usage=usage)
    row.update(reply_sha=sha(serial(result)), toolnames=[c['function']['name'] for c in calls])
    return result


def call(folder, meta, cfg, msg, deadline=None):
    if (cfg != CFG or meta['temperature'] not in {AUX, *TEMPS.values()}
            or type(msg['max_tokens']) is not int or not 0 < msg['max_tokens'] <= 16384):
        raise RuntimeError('configuration mismatch')
    payload = dict(messages=msg['messages'], model=cfg['model'], temperature=meta['temperature'],
                   stream=True, stream_options={'include_usage': True},
                   max_tokens=msg['max_tokens'], thinking={'type':'disabled'})
    if msg.get('tools'):
        payload.update(tools=msg['tools'])
    data = serial(payload)
    if len(data) > 750000 or held():
        raise RuntimeError('hold or oversize')
    if deadline and time.monotonic() >= deadline:
        raise TimeoutError('wall')
    journal = folder/'physical.jsonl'
    a, b, _ = RATES
    factor = peak()
    row = dict(meta, stream=True, experiment=H.name, uid=uuid.uuid4().hex, provider='DeepSeek',
               endpoint='https://'+route.HOST+CHAT, group=cfg['group'], requested=cfg['model'],
               returned=None, version=None, snapshot=None, fingerprint=None, request_id=None,
               max_tokens=payload['max_tokens'], thinking='disabled', body_sha=sha(data), started=now(),
               reserve=(max(len(data)+4096,128000)*a+payload['max_tokens']*b)*factor/1e6,
               price_window=factor, posted=False)
    secret = result = None
    try:
        con, proof = route.connect(path=CHAT)
        with contextlib.closing(con):
            if (proof['peer'] != con.sock.getpeername()[0] or proof['peer'] != route.PIN
                    or proof.get('fallback') is not False or con.auto_open or len(proof['origins']) != 2):
                raise ValueError('unexpected CDN')
            row.update(route=proof)
            if deadline and time.monotonic() >= deadline:
                raise TimeoutError('wall')
            con.sock.settimeout(235 if not deadline else min(235, max(1,deadline-time.monotonic())))
            secret = token(cfg['group'])
            log(journal,dict(row,event='start'))
            row['posted'] = True
            start = time.monotonic()
            con.request('POST', CHAT, data, {'Content-Type':'application/json', 'Accept':'text/event-stream',
                 'Connection':'close', 'Authorization':'Bearer '+secret, 'X-Client-Request-Id':row['uid']})
            resp = con.getresponse()
            row.update(http=resp.status, request_id=(resp.getheader('x-request-id') or resp.getheader('request-id')
                        or resp.getheader('x-ds-request-id') or resp.getheader('x-ds-trace-id')))
            if resp.getheader('cf-ray'):
                raise ValueError('unexpected CDN')
            result = decode(resp, row, start, deadline, payload, cfg)
    except Exception as exc:
        result = None
        row.update(error=redact(str(exc).replace(secret or 'not-a-key', '[redacted]')) or type(exc).__name__)
    finally:
        if 'charge' not in row:
            row.update(unknown=row['posted'], charge=row['reserve'] if row['posted'] else 0)
        row.update(finished=now(), event='error' if result is None else 'ok')
        log(journal,row)
    return result,row
