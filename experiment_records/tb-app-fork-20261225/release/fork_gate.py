"""Single-process DSH broker. Every arm and role shares the same charge and POST gate."""
import contextlib
import official_client as client
from settings200 import CFG, RATES, ARMS, TEMPS, CAP, AUX, FINGERPRINT
validation_inputs={}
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

from infra_tb import ROOT, log, now, read, redact, save, serial, sha

B = Path(__file__).resolve().parent
SOLVER = {'solver', 'agent', 'main', 'chat', 'default', 'completion'}
_lock = threading.Lock()
_pool = threading.BoundedSemaphore(4)
_plan = None
_bound = 0.


def require(ok, reason):
    if not ok:
        raise RuntimeError(reason)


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


_inputs={}
def set_inputs(inputs):
    require(_plan is not None and isinstance(inputs,dict),'initialize before loading inputs')
    require(set(inputs)=={p['id']+'/'+a for p in _plan['points'] for a in ARMS}
            and all(isinstance(h,str) and len(h)==64 for h in inputs.values()),'missing first inputs')
    require(not _inputs or _inputs==inputs,'input drift')
    _inputs.update(inputs)

def provider_check():
    require(_plan is not None and not held(),'preflight held')
    con,rt=client.route.connect()
    try:
        require(con.sock.getpeername()[0]==rt['peer']=='offline-peer-8.invalid' and rt['host']=='api.deepseek.com'
                and rt['fallback'] is False and len(rt['origins'])==2 and client.token(CFG['group']),'official route')
        return rt
    finally:con.close()

def initialize(plan):
    global _plan, _bound, _client
    require(_plan is None or _plan['id']==plan['id'], 'another campaign is loaded')
    require(plan['cfg']==CFG and plan['batch_ceiling_cny'] is plan['cap'] is None and plan['turns']==CAP
            and plan['arms']==list(ARMS) and plan['temperature']==TEMPS and plan['auxiliary_temperature']==AUX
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
    _client = client
    import limit200
    limit200.install()


def spent():
    with _lock:
        return _bound


def profile(cfg=CFG):
    require(cfg == CFG, 'wrong profile')
    return dict(maxRequests=400, maxTools=600, wallSeconds=7200, shellReceipts=True,
                costPolicy=None,route=dict(provider='official-deepseek', model=cfg['model'],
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
            result, row = _client.call(directory, dict(meta, physical=state['count'], stream=True),
                                       CFG, msg, state['deadline'])
        except Exception as exc:
            _halt('transport-failure', dict(error=str(exc)))
            raise
        with _lock:
            state['spent'] += row['charge']
            state['tokens'] += row.get('tokens',0)
            _bound += row['charge'] - reserve
            if row.get('done') and row.get('http')==200 and (
                    row.get('requested')!=CFG['model'] or row.get('returned')!=CFG['model'] or
                    row.get('fingerprint')!=FINGERPRINT):
                _halt('model-fingerprint-changed',row)
                raise RuntimeError('model fingerprint changed')
            if not result and time.monotonic()>=state['deadline']:
                if row.get('unknown'):raise RuntimeError('unresolved request at deadline')
                raise Limit('wall')
            # Trip before releasing the slot, even for non-authentication 502s.
            if row.get('http') in (400,401,402,403,404,422) or row.get('error') in (
                    'model mismatch','temperature mismatch','unexpected CDN','thinking on'):
                _halt('provider-mismatch',row)
            elif row.get('http') in (429,502,503,504) or (not result and row.get('posted') and not row.get('http')):
                _halt('provider-unavailable',row)
        return result, row


def _state(seconds):
    return dict(seen=set(), spent=0., count=0, decisions=0, tokens=0,
                deadline=time.monotonic()+min(seconds,7200), limit=None, error=None)


def next_hint(kind):
    if kind=='invalid_tool_json':
        return dict(role='user',content='Your tool arguments were not valid JSON. No tools from that response ran. Provide a single complete tool call with a valid JSON object and properly escaped strings.')
    require(kind=='output_limit','unknown recovery type')
    return dict(role='user',content='Your last response reached the per-message output limit. No tool from it ran. Provide one concise next action.')

def _respond(job,audit,offline,state,q):
    require('_cut_recovery' not in q and q['number']<10**12,'invalid request number')
    return _respond_one(job,audit,offline,state,q)

def _respond_one(job,audit,offline,state,q):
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
    temperature = TEMPS[job['arm']] if solver else AUX
    msg = {k:q[k] for k in ('messages','tools','max_tokens')}
    keys = [z['function']['name'] for z in msg['tools']]
    meta = dict(plan=_plan['id'],task=job['task'],arm=job['arm'],trial=job['id'],
                phase=job['phase'],role=role,logical=logical,step=step,temperature=temperature,
                benchmark=job['benchmark'],point=job['point'],repeat=job['repeat'],attempt=job['attempt'],branch=str(audit.parent.relative_to(B)))
    if not offline and solver:
        meta.update(initial_sha=sha(serial(msg)),recovery=bool(q.get('_cut_recovery')))
    ledger = audit/'host-ledger.jsonl'
    log(ledger,dict(meta,event='request',time=now(),tools=keys,chars=len(serial(msg)),
                    messages=len(msg['messages']),offline=offline))
    if solver and step==0:
        signature=sha(serial(msg))
        if offline:
            validation_inputs[(job['task'],job['arm'])]=msg
        else:
            require(_inputs.get(job['point']+'/'+job['arm'])==signature,'first request drift')
            log(audit/'initial-message.jsonl',dict(sha=signature,time=now(),arm=job['arm']))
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
        result,r=_call(audit.parent,state,dict(meta,retry=attempt-1),msg)
        if body is None:
            body=r['body_sha']
        require(body==r['body_sha'],'request drift')
        log(ledger,dict(meta,event=r['event'],time=now(),uid=r['uid'],spent=state['spent'],
                        retry=attempt-1,posted=r.get('posted'),tokens=r.get('tokens'),
                        error=r.get('error'),calls=r.get('toolnames')))
        if result:
            return result
        kind=r.get('error')
        bad_json=(kind=='invalid_tool_json' and r.get('finish_reason')=='tool_calls' and r.get('tool_json_error')
                  and r.get('http')==200 and not r.get('unknown') and not r.get('reply_sha'))
        cutoff=kind=='output_limit' and r.get('finish_reason')=='length'
        if (bad_json or cutoff) and solver and not held() and r.get('done') and r.get('tokens'):
            # No partial tool runs. Ask for one concise next decision, charging a new Solver turn.
            if step+1>=CAP or q.get('_cut_recovery'):
                if bad_json and step+1<CAP:raise RuntimeError('repeated invalid tool JSON')
                raise Limit('output_limit' if cutoff else 'solver_turns')
            hint=next_hint(kind)
            nxt=dict(q,number=10**12+logical,messages=msg['messages']+[hint],_cut_recovery=True)
            log(ledger,dict(event='format_recovery',reason=kind,time=now(),from_uid=r['uid'],step=step+1))
            return _respond_one(job,audit,offline,state,nxt)
        if held():
            break
        if r.get('posted'):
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
    require(_plan is not None and job['arm'] in ARMS and job['experiment']==_plan['id']
            and job['benchmark'] in ('tb21','appworld') and (offline or _inputs) and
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
