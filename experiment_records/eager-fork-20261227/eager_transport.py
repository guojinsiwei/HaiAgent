"""Only use the historical, attested official Guangdong peer for both text endpoints."""
import uuid,os,time,contextlib,json,threading,importlib.util
from pathlib import Path
import official_client as c
import official_route as r
import fork_gate as gate
from fork_gate import require,log,save,serial,now,sha,redact
from eager_core import PROMPT,TOPK,T
FP='73542ed2c8053d571c85d712aa4ac397'
ROOT=Path.cwd()
CTRL=Path(__file__).resolve().parent
def install_route(r):
    # The A record must still be returned for a Guangdong network. No alternative IP is allowed.
    original=r._dns_proof
    prefixes=('offline-peer-6.invalid/16','offline-peer-7.invalid/16','offline-peer-1.invalid/16','offline-peer-9.invalid/16','offline-peer-3.invalid/16','offline-peer-4.invalid/16','offline-peer-5.invalid/16','offline-peer-2.invalid/16')
    def proof():
        import types
        for subnet in prefixes:
            f=types.FunctionType(original.__code__,dict(original.__globals__,SUBNET=subnet,DNS_PATH=f'/resolve?name={r.HOST}&type=A&edns_client_subnet={subnet}'))
            try:
                a=f()
                if a['pinned']==r.PIN and r.PIN in a['answers']:return dict(a,subnet=subnet)
            except (OSError,ValueError):continue
        raise r.RouteError('Guangdong pin absent from official DNS chain')
    r._dns_proof=proof

def install():
    global beta
    require(r.PIN=='offline-peer-8.invalid' and r.HOST=='api.deepseek.com' and
            c.CFG['model']=='deepseek-flash' and r.PATH=='/v1/chat/completions','provider drift')
    install_route(r)
    # Shared origin, separate hardcoded URL path for prefix completion.
    spec=importlib.util.spec_from_file_location('fixed_prefix_route',r.__file__)
    beta=importlib.util.module_from_spec(spec)
    spec.loader.exec_module(beta)
    beta.PATH='/beta/chat/completions'
    beta.ENDPOINT='https://api.deepseek.com'+beta.PATH
    def proof(path):
        require(path==beta.PATH,'unapproved path')
        record,deadline=r._verify(r.PATH)
        record.update(endpoint=beta.ENDPOINT,verified_host_path=r.PATH)
        return record,deadline
    beta._verify=proof
    old=gate.held
    def stopped():
        return old() or any((CTRL/f).exists() for f in ('HOLD','DRAIN','USER-STOP','STOP','PAID_START_HOLD'))
    gate.held=stopped
    for route in (r,beta):
        con,s=route.connect(route.PATH)
        with contextlib.closing(con):
            require(con.sock.getpeername()[0]==r.PIN==s['peer'] and len(s['origins'])==2 and
                    not s['fallback'] and not con.auto_open,'route failure')
            save(ROOT/('prefix-route.json' if route is beta else 'route-eager.json'),s)
    require(not stopped() and c.token(c.CFG['group']),'hold')

def planner(folder,plan,pt,msg,phase):
    task=pt['task']
    source=sha(serial(msg))
    require(source==plan['inputs'][pt['id']+'/high'],'wrong initial state')
    base=msg['messages']+[dict(role='user',content=PROMPT)]
    def call(node,prefix,limit,scan):
        route=beta if prefix else r
        messages=base+([dict(role='assistant',prefix=True,content=prefix)] if prefix else [])
        body=dict(messages=messages,model=c.CFG['model'],max_tokens=limit,
                  temperature=T,stream=False,thinking={'type':'disabled'})
        if scan:body.update(logprobs=True,top_logprobs=TOPK)
        data=serial(body)
        require(0<len(data)<=750000,'oversize')
        uid=uuid.uuid4().hex
        j=folder/'physical.jsonl'
        row=dict(uid=uid,experiment=ROOT.name,plan=plan['id'],task=task,point=pt['id'],phase=phase,arm='eager-adapt',
                 role='eager-planning',node=node,physical=uid,source_sha=source,body_sha=sha(data),
                 prefix_sha=sha(prefix.encode()),temperature=T,max_tokens=limit,stream=False,top_k=TOPK if scan else None,
                 provider='DeepSeek',endpoint=route.ENDPOINT,group=c.CFG['group'],requested=body['model'],
                 returned=None,snapshot=None,version=None,fingerprint=None,request_id=None,thinking='disabled',
                 price_window=c.peak(),posted=False,unknown=False)
        a,b,_=c.RATES
        row['reserve']=(max(len(data)+4096,128000)*a+limit*b)*row['price_window']/1e6
        with gate._pool:
            require(not gate.held(),'stopped')
            key=None
            try:
                con,proof=route.connect(route.PATH)
                with contextlib.closing(con):
                    require(con.sock.getpeername()[0]==proof['peer']==r.PIN and len(proof['origins'])==2
                            and proof['fallback'] is False and not con.auto_open and not gate.held(),'blocked route')
                    row.update(route=proof,started=now())
                    key=c.token(c.CFG['group'])
                    log(j,dict(row,event='start'))
                    row['posted']=True
                    con.sock.settimeout(170)
                    con.request('POST',route.PATH,data,{'Content-Type':'application/json','Connection':'close',
                                 'Authorization':'Bearer '+key,'X-Client-Request-Id':uid})
                    res=con.getresponse()
                    row.update(http=res.status,request_id=res.getheader('x-request-id') or res.getheader('request-id')
                              or res.getheader('x-ds-trace-id') or res.getheader('x-ds-request-id'))
                    require(not res.getheader('cf-ray'),'unexpected CDN')
                    z=json.loads(res.read(8<<20))
                    row.update(usage=z.get('usage'),returned=z.get('model'),fingerprint=z.get('system_fingerprint') or res.getheader('x-system-fingerprint'),
                               version=z.get('model_version') or res.getheader('x-model-version'),
                               snapshot=z.get('model_snapshot') or z.get('snapshot') or res.getheader('x-model-snapshot'),
                               completion_id=z.get('id'),echo=z.get('temperature'))
                    if row['usage']:c.account(row)
                    require(res.status==200,'HTTP '+str(res.status)+' '+redact(str((z.get('error') or {}).get('message',''))))
                    require(row['returned']==body['model'] and row['fingerprint']==FP and row.get('tokens')
                            and (row['echo'] is None or abs(float(row['echo'])-T)<.0001),'wrong model or usage')
                    ch=z['choices'][0];text=ch['message'].get('content') or ''
                    tokens=(ch.get('logprobs') or {}).get('content') or []
                    require(ch['finish_reason'] in ('stop','length') and not ch['message'].get('reasoning_content')
                            and (text or prefix) and (not scan or tokens),'unavailable text distribution')
                    row.update(event='ok',finish_reason=ch['finish_reason'],reply_sha=sha(text.encode()),
                               logprob_count=len(tokens),done=True)
                    save(folder/(node+'.json'),dict(uid=uid,prefix=prefix,text=text,distribution=tokens))
                    return text,tokens,uid
            except Exception as exc:
                row.update(event='error',error=redact(str(exc).replace(key or 'not-secret','[hidden]')))
                if row.get('http') in (401,402,403,429) or (row.get('returned') and row.get('fingerprint')!=FP):
                    gate._halt('eager-provider-mismatch',row)
                raise RuntimeError(row['error']) from None
            finally:
                if 'charge' not in row:row.update(unknown=row['posted'],charge=row['reserve'] if row['posted'] else 0)
                log(j,dict(row,finished=now()))
    return call
