"""Single-process DSH broker. Every arm and role shares the same charge and POST gate."""
import contextlib
import importlib.util
import json
import math
import os
import socketserver
import tempfile
import threading
import time
import uuid
from http.server import BaseHTTPRequestHandler
from pathlib import Path

import wire
from wire import ROOT, log, now, read, redact, save, serial, sha

B = Path(__file__).resolve().parent
MINI = ROOT / 'rollout-single-1214-20261222'
PARENT = '43fca202ef3769dc0599df53f458eeeaaf10c007e468dc52b3eb8d247b6780be'
CFG = dict(group='DeepSeek 官K', model='deepseek-v4.1-flash-1214', account_reasoning=False)
RATES = (.28, 1.12, .0056)
SOLVER = {'solver', 'agent', 'main', 'chat', 'default', 'completion'}
_lock = threading.Lock()
_pool = threading.BoundedSemaphore(4)
_plan = None
_bound = 0.


def require(ok, reason):
    if not ok:
        raise RuntimeError(reason)


def _transport():
    # The mini SSE parser rejects tool calls. Use the frozen native DSH chat
    # transport with the new credential, tariff and hold checks, in a private module.
    src = ROOT.parent / 'ead-v4-dsh-deepseek-25-20261220' / 'deep.py'
    for p, digest in (
        (src, '211bad047eb04172e389d680c4fd970e76cf8af601e997d8051f7d2146b0206a'),
        (Path(wire.__file__), 'b2c7b7ef84c1aaa2fadb3c963477405df8b6564c0c8bee789c2d33ae98a64709'),
        (Path(wire.route.__file__), '0eac1462ca77273ce90b0f4a425a431fdc47ac071aaa91f3fc8808102fb92d30'),
    ):
        require(sha(p.read_bytes()) == digest, 'transport changed: ' + p.name)
    spec = importlib.util.spec_from_file_location('fork_transport', src)
    client = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(client)
    client.H = B
    client.pricing = lambda cfg: RATES if cfg == CFG else None
    client.token = _credential
    client.held = held
    return client


def _credential(group):
    auth = read(MINI / 'binding.json')
    require(auth['plan'] == PARENT and group == auth['group'] == CFG['group']
            and auth['suffix'] == 'a713', 'unexpected credential binding')
    directory = wire.ACCESS.parent
    f = directory / auth['file']
    require(f.parent == directory and f.is_file() and not f.is_symlink()
            and f.stat().st_uid == os.getuid() and not f.stat().st_mode & 0o077, 'credential permissions')
    key = f.read_text().strip()
    require(key.startswith('sk-') and key.endswith(auth['suffix']), 'credential mismatch')
    require(not held(), 'on hold')
    return key


def held():
    return any((p / f).exists() for p in (ROOT, B)
               for f in ('HOLD', 'DRAIN', 'USER-STOP', 'STOP', 'PAID_START_HOLD'))


def _halt(reason, row=None):
    row = row or {}
    event = dict(at=now(), plan=_plan['id'], reason=reason, http=row.get('http'),
                 error=redact(str(row.get('error', ''))), uid=row.get('uid'),
                 request_id=row.get('request_id'))
    try:
        with (B / 'HOLD').open('xb') as f:
            f.write(serial(event))
    except FileExistsError:
        pass


def initialize(plan):
    global _plan, _bound, _client
    require(_plan is None or _plan['id']==plan['id'], 'another campaign is loaded')
    require(plan['cfg']==CFG and plan['batch_ceiling_cny'] is plan['cap'] is plan['turns'] is None
            and (plan['maxRequests'], plan['maxTools'], plan['seconds'])==(400,600,7200), 'campaign drift')
    # Called with campaign.lock held and before starting any worker. A start
    # with no matching terminal row remains charged at its full reservation.
    ledger = {}
    for f in B.rglob('physical.jsonl'):
        for line in f.read_bytes().splitlines():
            r = json.loads(line)
            require(r['plan']==plan['id'], 'foreign request ledger')
            ledger[r['uid']] = r.get('charge', r['reserve'])
    _bound = math.fsum(ledger.values())
    _plan = plan
    _client = _transport()


def spent():
    with _lock:
        return _bound


def profile(cfg=CFG):
    require(cfg == CFG, 'wrong profile')
    return dict(maxRequests=400, maxTools=600, wallSeconds=7200, shellReceipts=True,
                costPolicy=None,route=dict(provider='relaycore-deepseek', model=cfg['model'],
                                           maxInputTokens=128000, maxOutputTokens=16384))


class Limit(Exception):
    """A branch-local limit permits scoring the actual current patch."""


def _call(directory, state, meta, msg):
    global _bound
    a,b,_ = RATES
    reserve = (max(128000, len(serial(msg))+8192)*a + msg['max_tokens']*b)*2/1e6
    with _pool:
        with _lock:
            require(not held(), 'on hold')
            if time.monotonic() >= state['deadline']:
                raise Limit('wall')
            if state['count'] >= 400:
                raise Limit('physical_requests')
            _bound += reserve
            state['count'] += 1
        # The transport records start before POST, terminal status after body
        # validation, and the full reserve for any POST with unknown usage.
        try:
            result, row = _client.call(directory, dict(meta, physical=state['count'], stream=False),
                                       CFG, msg, state['deadline'])
        except Exception as exc:
            _halt('transport-failure', dict(error=str(exc)))
            raise
        with _lock:
            state['spent'] += row['charge']
            state['tokens'] += row.get('tokens',0)
            _bound += row['charge'] - reserve
            if not result and time.monotonic()>=state['deadline']:
                raise Limit('wall')
            # Trip before releasing the slot, even for non-authentication 502s.
            if row.get('http') in (401,402,403) or row.get('error') in (
                    'model mismatch','temperature mismatch','unexpected CDN','thinking on'):
                _halt('provider-mismatch',row)
            elif row.get('http') in (429,502,503,504) or (not result and row.get('posted') and not row.get('http')):
                _halt('provider-unavailable',row)
        return result, row


def _state(seconds):
    return dict(seen=set(), spent=0., count=0, decisions=0, tokens=0,
                deadline=time.monotonic()+min(seconds,7200), limit=None, error=None)


def probe():
    """One tiny tool-shaped request on the actual pinned route. Never execute the returned call."""
    require(_plan is not None and not held(), 'probe held')
    directory = B/'preflight'/('probe-'+uuid.uuid4().hex)
    directory.mkdir(mode=0o700,parents=True)
    msg = dict(messages=[dict(role='user',content='Call the check tool exactly once with no arguments.')],
               tools=[dict(type='function',function=dict(name='check',description='Check wiring',
                           parameters=dict(type='object',properties={})))],max_tokens=128)
    meta = dict(plan=_plan['id'], task='synthetic-tool-check', arm='probe', trial=directory.name,
                phase='preflight', role='tool_check', logical=1, step=0, temperature=.3, attempt=1)
    result,row = _call(directory,_state(120),meta,msg)
    ok = bool(result and row['toolnames']==['check'])
    if not ok:
        _halt('provider-unavailable' if not row.get('http') else 'tool-probe-failure',row)
    save(directory/'outcome.json',dict(ok=ok,uid=row['uid'],at=now()))
    return ok


def _respond(job,audit,offline,state,q):
    role,logical = q['role'],q['number']
    require(type(logical)==int and logical>0 and logical not in state['seen']
            and isinstance(role,str) and 0<len(role)<=80 and type(q['max_tokens'])==int
            and 0<q['max_tokens']<=16384,'invalid or repeated request')
    solver = role in SOLVER
    step = state['decisions']
    if not state['seen']:
        state['deadline']=read(audit/'solver-start.json')['monotonic']+job['wall']
    if time.monotonic() >= state['deadline']:
        raise Limit('wall')
    if state['count']>=400:
        raise Limit('physical_requests')
    tools=audit/'device/tools.jsonl'
    if tools.is_file() and len(tools.read_bytes().splitlines())>=600:
        raise Limit('tools')
    state['seen'].add(logical)
    state['decisions'] += int(solver)
    temperature = 1. if solver and job['arm']=='high' else .3
    msg = {k:q[k] for k in ('messages','tools','max_tokens')}
    keys = [z['function']['name'] for z in msg['tools']]
    meta = dict(plan=_plan['id'],task=job['task'],arm=job['arm'],trial=job['id'],
                phase=job['phase'],role=role,logical=logical,step=step,temperature=temperature,
                benchmark='SWE-Verified',branch=str(audit.parent.relative_to(B)))
    ledger = audit/'host-ledger.jsonl'
    log(ledger,dict(meta,event='request',time=now(),tools=keys,chars=len(serial(msg)),
                    messages=len(msg['messages']),offline=offline))
    if offline:
        calls=[]
        if solver and step==0 and 'bash' in keys:
            calls=[dict(type='function',id='call_probe_1',function=dict(name='bash',
                   arguments='{"command":"pwd","description":"Check current working directory"}'))]
        return dict(id='mock-'+str(logical),model=CFG['model'],
                    content='' if calls else ('OK' if solver else '{}'),calls=calls,
                    usage=dict(prompt_tokens=500,completion_tokens=16,total_tokens=516,
                               prompt_tokens_details=dict(cached_tokens=0)))
    body=None
    for attempt in range(1,5):
        if attempt>1:
            time.sleep(2**(attempt-1))
        result,r=_call(audit.parent,state,dict(meta,attempt=attempt),msg)
        if body is None:
            body=r['body_sha']
        require(body==r['body_sha'],'request drift')
        log(ledger,dict(meta,event=r['event'],time=now(),uid=r['uid'],spent=state['spent'],
                        attempt=attempt,posted=r.get('posted'),tokens=r.get('tokens'),
                        error=r.get('error'),calls=r.get('toolnames')))
        if result:
            return result
        if held():
            break
        if r.get('posted'):
            # Never resample an answer on quality or syntax. Only retry an
            # explicitly rejected, generic upstream validation error once.
            if not (attempt==1 and r.get('http')==400 and not r.get('usage') and
                    r.get('error','').startswith('HTTP 400 The request is invalid.')):
                break
    if not r.get('posted') and not held():
        _halt('provider-unavailable',r)
    raise RuntimeError(r.get('error','transport failed'))


class Handler(BaseHTTPRequestHandler):
    def log_message(self,*args):
        pass

    def do_POST(self):
        s=self.server
        state=s.state
        try:
            n=int(self.headers['Content-Length'])
            require(self.path=='/model' and 0<n<=800000 and not state['limit'] and not state['error'],
                    'rejected')
            self.connection.settimeout(30)
            data=serial(_respond(s.job,s.audit,s.offline,state,json.loads(self.rfile.read(n))))
            code=200
        except Exception as exc:
            if isinstance(exc,Limit):
                state['limit']=str(exc)
                save(s.audit/'limit.json',dict(at=now(),reason=str(exc),solver=state['decisions'],
                                               physical=state['count'],spent=state['spent']))
            elif not state['error'] and not state['limit']:
                state['error']=redact(str(exc)) or type(exc).__name__
                save(s.audit/'provider-stop.json',dict(time=now(),reason=state['error']))
            data=serial(dict(reason=state['limit'] or state['error'],time=now()))
            code=502
        try:
            self.send_response(code)
            self.send_header('Content-Length',str(len(data)))
            self.end_headers()
            self.wfile.write(data)
        except OSError:
            if time.monotonic()>=state['deadline']:
                state['limit']='wall'
            elif code==200:
                state['error']='gate response delivery interrupted'


@contextlib.contextmanager
def gate(job,evo_policy,directory,offline):
    require(_plan is not None and job['arm'] in ('delta_v4','high','rb') and
            job.get('cfg',CFG)==CFG and job['phase'] in ('smoke','formal','canary') and
            offline==(job['phase']=='smoke'),'unapproved job')
    audit=Path(directory)
    require(not (audit.parent/'physical.jsonl').exists() and not (audit.parent/'meter.json').exists(),
            'attempt already used')
    with tempfile.TemporaryDirectory(prefix='dsh-fork-') as tmp:
        d=Path(tmp)
        save(d/'config.json',dict(job=job,profile=profile(),worker=sha((B/'worker.mjs').read_bytes())))
        save(d/'policy.json',dict(workflow=None))
        state=_state(job['wall'])
        with socketserver.UnixStreamServer(str(d/'gate.sock'),Handler) as s:
            s.job,s.audit,s.offline,s.state=job,audit,offline,state
            th=threading.Thread(target=s.serve_forever,kwargs=dict(poll_interval=.1),daemon=True)
            th.start()
            try:
                yield d
            finally:
                s.shutdown()
                th.join()
                save(audit.parent/'meter.json',dict(physical=state['count'],logical=len(state['seen']),
                     solver=state['decisions'],spent=state['spent'],tokens=state['tokens'],offline=offline,
                     failed=bool(state['error'] or not state['seen']),limit=state['limit'],error=state['error']))
            require(state['seen'] and not state['error'],state['error'] or 'no DSH requests')
