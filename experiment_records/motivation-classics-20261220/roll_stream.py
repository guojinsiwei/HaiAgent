"""Pinned chat SSE for the existing three-arm rollout, with one receipt per physical request."""
import contextlib
import json
import os
import socket
import subprocess
import threading
import time
import uuid
from wire import ROOT, CHAT, bill, log, now, peak, redact, route, serial, sha, token

MAX_BYTES = 8 << 20
IDLE = 330
TOTAL = 1200


def critic_check(text, catalog):
    p = subprocess.run([os.environ['DELTA_NODE'], str(ROOT/'roll_critic_check.mjs')],
                       input=serial(dict(text=text, catalog=catalog)), stdout=subprocess.PIPE,
                       stderr=subprocess.PIPE, timeout=15, check=True, cwd=ROOT,
                       env={'PATH':os.environ['PATH'], 'LANG':'C.UTF-8'})
    return json.loads(p.stdout)


def chunks(resp, row, start):
    """No partial answer, including on a clean TCP close without the provider end marker."""
    if 'event-stream' not in (resp.getheader('content-type') or '').lower():
        raw = resp.read(MAX_BYTES + 1)
        row.update(received_bytes=len(raw), mode='json')
        if len(raw)>MAX_BYTES or not raw.strip():
            raise ValueError('oversize or empty body')
        yield json.loads(raw)
        return
    row.update(mode='sse', done=False, received_bytes=0)
    pending = []
    while row['received_bytes'] < MAX_BYTES:
        line = resp.readline(MAX_BYTES - row['received_bytes'] + 1)
        if not line:
            raise ValueError('SSE EOF before DONE')
        row['received_bytes'] += len(line)
        if row['received_bytes'] > MAX_BYTES:
            break
        row.setdefault('first_byte_s',round(time.monotonic()-start,3))
        line = line.rstrip(b'\r\n')
        if line.startswith(b'data:'):
            pending.append(line[5:].lstrip())
        elif not line and pending:
            data = b'\n'.join(pending).strip()
            pending.clear()
            if data == b'[DONE]':
                row['done'] = True
                return
            if data:
                yield json.loads(data)
    raise ValueError('oversize SSE')


def receive(resp, row, start):
    pieces = []
    fields = {'model':'returned','model_version':'version','snapshot':'snapshot',
              'model_snapshot':'snapshot','system_fingerprint':'fingerprint','id':'completion_id',
              'temperature':'echo'}
    row.update(frames=0, reasoning_bytes=0, answer_bytes=0, finish_reason=None)
    for x in chunks(resp, row, start):
        if not isinstance(x,dict):
            raise ValueError('unexpected response shape')
        row['frames'] += 1
        for k,key in fields.items():
            v=x.get(k)
            if v is not None and v!='':
                if row.get(key) is not None and row[key]!=v:
                    raise ValueError('model mismatch' if key=='returned' else 'inconsistent '+key)
                row[key]=v
        if x.get('error'):
            err=x['error']
            msg=err.get('message') if isinstance(err,dict) else err
            raise ValueError('provider: '+str(msg)[:220])
        if x.get('usage'):
            row['usage']=x['usage']
        for choice in x.get('choices') or []:
            if choice.get('index',0)!=0:
                raise ValueError('unexpected choice')
            m=choice.get('delta') or choice.get('message') or {}
            trace=m.get('reasoning_content') or m.get('reasoning') or m.get('thinking')
            if trace:
                row['reasoning_bytes']+=len(trace.encode()) if isinstance(trace,str) else len(serial(trace))
            if m.get('tool_calls') or m.get('function_call'):
                row['invalid_tool']=True
            part=m.get('content')
            if part:
                if not isinstance(part,str) or row['finish_reason']:
                    raise ValueError('invalid text delta')
                row.setdefault('first_content_s',round(time.monotonic()-start,3))
                pieces.append(part)
                row['answer_bytes']+=len(part.encode())
            if choice.get('finish_reason'):
                if row['finish_reason'] and row['finish_reason']!=choice['finish_reason']:
                    raise ValueError('inconsistent finish')
                row['finish_reason']=choice['finish_reason']
    return ''.join(pieces)


def validate(row, text, cfg, payload, pricing):
    u=row.get('usage')
    if not isinstance(u,dict) or any(k not in u for k in ('prompt_tokens','completion_tokens')):
        raise ValueError('missing usage')
    n,o=u['prompt_tokens'],u['completion_tokens']
    cache=u.get('prompt_cache_hit_tokens',(u.get('prompt_tokens_details') or {}).get('cached_tokens',0)) or 0
    if not all(type(z) is int and z>=0 for z in (n,o,cache)) or not n or not o or cache>n or u.get('total_tokens',n+o)!=n+o:
        raise ValueError('invalid usage')
    row.update(charge=bill(pricing,dict(prompt=n,completion=o,cache=cache),row['price_window']),tokens=n+o)
    if row.get('returned')!=payload['model']:
        raise ValueError('model mismatch' if row.get('returned') else 'missing model')
    if row.get('echo') is not None and abs(float(row['echo'])-payload['temperature'])>.0001:
        raise ValueError('temperature mismatch')
    rt=(u.get('completion_tokens_details') or {}).get('reasoning_tokens')
    row.update(reasoning_tokens=rt, reasoning_present=bool(row['reasoning_bytes'] or rt),
               reasoning_field=bool(row['reasoning_bytes']))
    if rt is not None and (type(rt) is not int or not 0<=rt<=o):
        raise ValueError('invalid reasoning counters')
    if row['reasoning_present'] and not cfg.get('account_reasoning'):
        raise ValueError('thinking on')
    if row.get('invalid_tool'):
        raise ValueError('invalid tool')
    if row['finish_reason']!='stop' or not text.strip():
        raise ValueError('not completed')
    if o>payload['max_tokens'] or o>len(text.encode())+17+max(rt or 0,row['reasoning_bytes']+2):
        raise ValueError('unexplained output')
    if not row.get('completion_id'):
        raise ValueError('missing completion id')
    if row['role']=='critic':
        catalog=json.loads(payload['messages'][-1]['content'])['requirement_catalog']
        check=critic_check(text,catalog)
        row['critic_validation']={k:check[k] for k in ('ok','decision','checks','gaps') if k in check}
        if not check.get('ok'):
            raise ValueError('critic invalid: '+str(check.get('error','invalid response'))[:125])
    return dict(id=row['completion_id'],model=row['returned'],content=text,calls=[],
                usage=dict(prompt_tokens=n,completion_tokens=o,total_tokens=n+o,prompt_tokens_details=dict(cached_tokens=cache)))


@contextlib.contextmanager
def watchdog(tls, seconds):
    # Also cap continuous keepalives. HTTPResponse may take ownership of the TLS socket.
    with socket.fromfd(tls.fileno(),tls.family,tls.type,tls.proto) as guard:
        def expire():
            with contextlib.suppress(OSError):
                guard.shutdown(socket.SHUT_RDWR)
        timer=threading.Timer(seconds,expire)
        timer.daemon=True
        timer.start()
        try:
            yield
        finally:
            timer.cancel()
            timer.join()


def transport(api,repair):
    def call(folder,meta,cfg,msg,deadline=None):
        start=time.monotonic()
        stop=min(deadline or start+TOTAL,start+TOTAL)
        payload=dict(messages=msg['messages'],model=cfg['model'],temperature=meta['temperature'],
                     stream=True,stream_options={'include_usage':True},max_tokens=msg['max_tokens'],
                     thinking={'type':'disabled'},reasoning_effort='none')
        data=serial(payload)
        if len(data)>750000 or msg.get('tools') or cfg!=api.CFG:
            raise ValueError('unexpected request')
        journal=folder/'physical.jsonl'
        pricing=api.deep.pricing(cfg)
        a,b,_=pricing
        factor=peak()
        row=dict(meta,experiment=api.B.name,repair=repair,uid=uuid.uuid4().hex,provider='RelayCore',
                 endpoint='https://'+route.HOST+CHAT,group=cfg['group'],requested=cfg['model'],
                 returned=None,version=None,snapshot=None,fingerprint=None,request_id=None,
                 max_tokens=payload['max_tokens'],thinking='disabled',reasoning_effort='none',
                 body_sha=sha(data),started=now(),input_bytes=len(data),stream=True,
                 reserve=(max(len(data)+4096,128000)*a+msg['max_tokens']*b)*factor/1e6,
                 price_window=factor,posted=False,stage='connect')
        secret=None
        result=None
        try:
            if api.held() or time.monotonic()>=stop:
                raise ValueError('held or time exhausted')
            con,proof=route.connect(path=CHAT)
            with contextlib.closing(con):
                if (proof['peer']!=con.sock.getpeername()[0] or con.auto_open or proof['fallback']
                        or len(proof['origins'])!=2):
                    raise ValueError('unexpected CDN')
                row.update(route=proof,stage='send')
                secret=token(cfg['group'])
                remaining=stop-time.monotonic()
                if api.held() or remaining<=0:
                    raise ValueError('held or time exhausted')
                con.sock.settimeout(min(IDLE,remaining))
                with watchdog(con.sock,remaining):
                    log(journal,dict(row,event='start'))
                    row['posted']=True
                    con.request('POST',CHAT,data,{'Content-Type':'application/json','Accept':'text/event-stream',
                                'Connection':'close','Authorization':'Bearer '+secret,'X-Client-Request-Id':row['uid']})
                    row['stage']='headers'
                    with con.getresponse() as resp:
                        row.update(http=resp.status,headers_s=round(time.monotonic()-start,3),stage='response',
                                   request_id=resp.getheader('x-request-id') or resp.getheader('request-id'),
                                   version=resp.getheader('x-model-version'),snapshot=resp.getheader('x-model-snapshot'),
                                   fingerprint=resp.getheader('x-system-fingerprint'))
                        if resp.getheader('cf-ray'):
                            raise ValueError('unexpected CDN')
                        if resp.status!=200:
                            raw=resp.read(65536)
                            try:
                                err=json.loads(raw).get('error') or {}
                                why=err.get('message') if isinstance(err,dict) else str(err)
                            except (ValueError,AttributeError):
                                why='non-JSON error'
                            raise ValueError(f'HTTP {resp.status} {str(why)[:180]}')
                        text=receive(resp,row,start)
            row['stage']='validate'
            answer=validate(row,text,cfg,payload,pricing)
            row.update(reply_sha=sha(serial(answer)),toolnames=[],stage='complete')
            result=answer
        except Exception as e:
            row.update(error=redact(str(e).replace(secret or 'not-a-key','[redacted]')),exception=type(e).__name__)
        finally:
            if 'charge' not in row:
                row.update(unknown=row['posted'],charge=row['reserve'] if row['posted'] else 0)
            row.update(finished=now(),elapsed=round(time.monotonic()-start,3),event='ok' if result else 'error')
            log(journal,row)
        return result,row
    return call
