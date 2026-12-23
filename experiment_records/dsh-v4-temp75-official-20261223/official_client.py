"""Official DeepSeek, per-request route and usage ledger. Credential never enters a container."""
from pathlib import Path as P
import contextlib, datetime, json, os, re, stat, time, uuid
import official_route as route
from settings75 import CFG, RATES, TEMPS
from wire import serial, sha, log, redact, now, bill
H=P(__file__).resolve().parent
CHAT=route.PATH
def held():
    return any((d/m).exists() for d in (H,H.parent) for m in ('HOLD','STOP','DRAIN','USER-STOP','PAID_START_HOLD'))

def token(group):
    if group != CFG['group'] or held():raise RuntimeError('wrong group or stopped')
    path=P.home()/'.config/hld-benchmark-credentials/deepseek-official.key'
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

def call(folder,meta,cfg,msg,deadline=None):
    if cfg!=CFG or meta['temperature'] not in TEMPS.values():raise RuntimeError('configuration mismatch')
    t=meta['temperature'];model=cfg['model']
    payload=dict(messages=msg['messages'],model=model,temperature=t,stream=False,max_tokens=msg['max_tokens'],
                 thinking={'type':'disabled'})
    if msg.get('tools'):payload.update(tools=msg['tools'])
    data=serial(payload)
    if len(data)>750000 or held():raise RuntimeError('hold or oversize')
    if deadline and time.monotonic()>=deadline:raise TimeoutError('wall')
    journal=folder/'physical.jsonl'
    a,b,c=RATES
    factor=peak()
    row=dict(meta,experiment=H.name,uid=uuid.uuid4().hex,provider='DeepSeek',endpoint='https://'+route.HOST+CHAT,
        group=cfg['group'],requested=model,returned=None,version=None,snapshot=None,fingerprint=None,request_id=None,
        max_tokens=payload['max_tokens'],thinking='disabled',body_sha=sha(data),started=now(),
        reserve=(max(len(data)+4096,128000)*a+payload['max_tokens']*b)*factor/1e6,price_window=factor,posted=False)
    secret=None;err=None;result=None
    try:
        con,proof=route.connect(path=CHAT)
        with contextlib.closing(con):
            assert proof['peer']==con.sock.getpeername()[0] and not con.auto_open and len(proof['origins'])==2
            row.update(route=proof)
            con.sock.settimeout(235 if not deadline else min(235,max(1,deadline-time.monotonic())))
            secret=token(cfg['group'])
            log(journal,dict(row,event='start'))
            row['posted']=True
            con.request('POST',CHAT,data,{'Content-Type':'application/json','Accept':'application/json','Connection':'close',
                 'Authorization':'Bearer '+secret,'X-Client-Request-Id':row['uid']})
            resp=con.getresponse()
            row.update(http=resp.status,request_id=resp.getheader('x-request-id')or resp.getheader('request-id'))
            if not row['request_id']: row['request_id']=resp.getheader('x-ds-request-id') or resp.getheader('x-ds-trace-id')
            if resp.getheader('cf-ray'):raise ValueError('unexpected CDN')
            raw=resp.read(8388608)
            try:x=json.loads(raw)
            except ValueError:x={}
            if not isinstance(x,dict):raise ValueError('unexpected body')
            row.update(returned=x.get('model'),version=x.get('model_version')or resp.getheader('x-model-version'),snapshot=x.get('snapshot')or x.get('model_snapshot')or resp.getheader('x-model-snapshot'),
                fingerprint=x.get('system_fingerprint')or resp.getheader('x-system-fingerprint'),usage=x.get('usage'),completion_id=x.get('id'),echo=x.get('temperature'))
            if resp.status!=200:raise ValueError('HTTP '+str(resp.status)+' '+str((x.get('error')or{}).get('message',''))[:180])
            u=x.get('usage')or{}
            n=u['prompt_tokens'];o=u['completion_tokens']
            cache=u.get('prompt_cache_hit_tokens',(u.get('prompt_tokens_details')or{}).get('cached_tokens',0))or 0
            if not all(type(z)is int and z>=0 for z in (n,o,cache))or not n or not o or cache>n or u.get('total_tokens',n+o)!=n+o:raise ValueError('usage')
            stat=dict(prompt=n,completion=o,cache=cache)
            row.update(charge=bill((a,b,c),stat,factor),tokens=n+o)
            if x.get('model') not in (model,'deepseek-v4.1-flash-1214'):raise ValueError('model mismatch')
            if x.get('temperature')is not None and abs(float(x['temperature'])-t)>0.0001:raise ValueError('temperature mismatch')
            ch=x['choices'][0];m=ch['message'];tc=m.get('tool_calls')or[];text=m.get('content')or''
            rt=(u.get('completion_tokens_details')or{}).get('reasoning_tokens')
            trace=m.get('reasoning_content')or m.get('reasoning')
            row.update(reasoning_tokens=rt,reasoning_present=bool(trace or rt),reasoning_field=bool(trace))
            if rt is not None and (type(rt)is not int or not 0<=rt<=o):raise ValueError('invalid reasoning counters')
            if (trace or rt) and not cfg.get('account_reasoning'):raise ValueError('thinking on')
            if o>payload['max_tokens']:raise ValueError('unexplained output')
            if ch['finish_reason']not in ('stop','tool_calls')or not(text.strip()or tc):raise ValueError('not completed')
            allowed={a['function']['name']for a in payload.get('tools',[])}
            seen=set()
            for a0 in tc:
                if not (a0.get('id')and a0['id']not in seen and a0['function']['name']in allowed and isinstance(json.loads(a0['function']['arguments']),dict)):raise ValueError('invalid tool')
                seen.add(a0['id'])
            result=dict(id=x['id'],model=model,content=text,calls=tc,usage=dict(prompt_tokens=n,completion_tokens=o,total_tokens=n+o,prompt_tokens_details=dict(cached_tokens=cache)))
            row.update(reply_sha=sha(serial(result)),toolnames=[c0['function']['name']for c0 in tc])
    except Exception as e:
        err=redact(str(e).replace(secret or 'not-a-key','[redacted]'))
        row.update(error=err)
    finally:
        if 'charge' not in row:row.update(unknown=row['posted'],charge=row['reserve'] if row['posted'] else 0)
        row.update(finished=now(),event='error' if err is not None else 'ok')
        log(journal,row)
    return result,row
