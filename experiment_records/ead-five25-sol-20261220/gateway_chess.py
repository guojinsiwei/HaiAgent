from deep import *
import socketserver,tempfile
from http.server import BaseHTTPRequestHandler
from datetime import datetime
from collections import Counter

def retry_generic_400(row):
    """Only the observed delayed, empty RelayCore rejection. Never retry a specific validation error."""
    if not (row.get('http')==400 and row.get('attempt')==1 and row.get('posted')
            and row.get('provider')=='RelayCore' and row.get('request_id')
            and row.get('event')=='error' and row.get('usage') is None
            and not row.get('completion_id') and not row.get('returned')):return False
    msg=row.get('error','').split('（请求未完成，',1)[0].strip()
    return (msg=='HTTP 400 The request is invalid.' and
            (datetime.fromisoformat(row['finished'])-datetime.fromisoformat(row['started'])).total_seconds()>=15)

def profile(cfg):
    p=read(V/'delta2_evo/profiles/tb2-gpt.json')
    a,b,c=pricing(cfg)
    p['costPolicy'].update(provider='relaycore-deepseek',model=cfg['model'],inputPerMillion=2*a,outputPerMillion=2*b,
                           cacheReadPerMillion=2*c,priceBasis='nominal peak CNY; host accounts by physical request')
    return p

def respond(job,audit,offline,state,q):
    role=q['role']; logical=q['number']
    if not (type(logical)==int and logical>0 and isinstance(role,str)and len(role)<=80 and
            logical not in state['seen'] and 0<q['max_tokens']<=16384):raise ValueError('bad logical request')
    state['seen'].add(logical)
    solver=role in ('solver','agent','main','chat','default','completion')
    step=state['decisions']
    if solver:state['decisions']+=1
    t=curve(step)if solver and job['arm']=='ead'else .3
    msg={k:q[k]for k in ('messages','tools','max_tokens')}
    keys=[z['function']['name']for z in msg['tools']]
    meta=dict(task=job['task'],arm=job['arm'],trial=job['id'],phase=job['phase'],role=role,logical=logical,step=step,temperature=t)
    log(audit/'host-ledger.jsonl',dict(meta,event='request',time=now(),tools=keys,chars=len(serial(msg)),messages=len(q['messages'])))
    cfg=job['cfg']
    if offline:
        mock=[]
        if logical==1 and 'bash'in keys:
            mock=[dict(type='function',id='call_probe_1',function=dict(name='bash',arguments='{"command":"pwd","description":"Check current working directory"}'))]
        return dict(id='mock-'+str(logical),model=cfg['model'],content=''if mock else 'OK',calls=mock,
                    usage=dict(prompt_tokens=500,completion_tokens=16,total_tokens=516,prompt_tokens_details=dict(cached_tokens=0)))
    a,b,c=pricing(cfg)
    after400=None
    sent=0
    dial_failures=0
    body=None
    # Only confirmed pre-POST TLS EOF has a separate retry allowance.
    # All dials, including pre-POST failures, still consume the global 400 cap.
    for attempt in range(1,9):
        if held():raise RuntimeError('on hold')
        if attempt>1:
            pause=2**min(attempt-1,3)+random.random()
            if time.monotonic()+pause>=state['deadline']:raise TimeoutError('wall')
            time.sleep(pause)
        if time.monotonic()>=state['deadline']:raise TimeoutError('wall')
        reserve=(max(128000,len(serial(msg))+8192)*a+16384*b)*2/1e6
        if state['count']>=400 or state['spent']+reserve>50:raise RuntimeError('budget limit')
        if job['phase']=='canary' and state['count']>=18:raise RuntimeError('canary budget')
        state['count']+=1
        r,row=call(audit.parent,dict(meta,attempt=attempt,physical=state['count'],post_ordinal=sent+1),cfg,msg,state['deadline'])
        state['spent']+=row['charge']
        pre_tls=(row.get('posted') is False and row.get('event')=='error' and not row.get('http')
                 and row.get('charge')==0 and not row.get('unknown')
                 and 'UNEXPECTED_EOF_WHILE_READING' in row.get('error',''))
        if pre_tls:dial_failures+=1
        else:sent+=1
        log(audit/'host-ledger.jsonl',dict(meta,event=row['event'],time=now(),uid=row['uid'],spent=state['spent'],
            pre_tls=pre_tls,dial_failures=dial_failures,attempts_used=sent,posted=row.get('posted'),
            tokens=row.get('tokens'),error=row.get('error'),calls=row.get('toolnames')))
        if body is None:body=row['body_sha']
        if body!=row['body_sha']:raise RuntimeError('logical request drift')
        if r:return r
        if pre_tls:
            if dial_failures>=4:break
            continue
        if after400 or sent>=4:break
        if retry_generic_400(row):
            after400=row['uid']
            log(audit/'http400.jsonl',dict(meta,time=now(),uid=after400,request_id=row['request_id'],
                action='single_same_body_retry',body_sha=row['body_sha'],roles=Counter(m['role'] for m in msg['messages']),
                call_count=sum(len(m.get('tool_calls') or []) for m in msg['messages'])))
            continue
        if row.get('http') in (400,401,402,403) or row.get('error') in ('model mismatch','temperature mismatch','unexpected CDN'):break
    raise RuntimeError(row.get('error','failed'))

class Handler(BaseHTTPRequestHandler):
    def log_message(self,*args):pass
    def do_POST(self):
        s=self.server
        try:
            n=int(self.headers['Content-Length'])
            if self.path!='/model' or not 0<n<=800000 or s.failed:raise ValueError('rejected')
            data=serial(respond(*s.args,json.loads(self.rfile.read(n))))
            self.send_response(200)
        except Exception as exc:
            s.failed=True
            data=serial(dict(reason=redact(str(exc))[:350],time=now()))
            (s.args[1]/'provider-stop.json').write_bytes(data)
            self.send_response(502)
        self.send_header('Content-Length',str(len(data)))
        self.end_headers()
        try:self.wfile.write(data)
        except OSError:pass

@contextlib.contextmanager
def gate(job,evo_policy,directory,offline):
    audit=directory
    with tempfile.TemporaryDirectory(prefix='eds-')as tmp:
        d=P(tmp)
        save(d/'config.json',dict(job=job,profile=profile(job['cfg']),worker=sha((H/'worker.mjs').read_bytes())))
        save(d/'policy.json',dict(workflow=None))
        state=dict(seen=set(),spent=0.,count=0,decisions=0,deadline=time.monotonic()+job['wall'])
        with socketserver.UnixStreamServer(str(d/'gate.sock'),Handler)as s:
            s.args=(job,audit,offline,state);s.failed=False
            th=threading.Thread(target=s.serve_forever,daemon=True);th.start()
            try:yield d
            finally:
                s.shutdown();th.join()
                save(audit.parent/'meter.json',dict(physical=state['count'],logical=len(state['seen']),solver=state['decisions'],spent=state['spent'],failed=s.failed))
            if not state['seen'] or s.failed:raise RuntimeError('DSH gateway incomplete')

