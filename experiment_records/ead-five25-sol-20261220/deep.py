"""Host-only DeepSeek client. Connection, peer proof and credential scope shared with the original SWE experiment."""
import os,json,sys,uuid,hashlib,contextlib,time,math,re,random,threading
from pathlib import Path as P
H=P(__file__).resolve().parent
B=H.parent
V=B/'dv4-original-25-20261219/live'
C=B/'motivation-classics-20261220'
os.umask(0o077)
sys.path.insert(0,str(C))
from wire import serial,sha,read,save,log,route,token,redact,now,CHAT,peak,price,bill
sys.path.pop(0)
def held():return any((H/k).exists() for k in ('HOLD','STOP','USER-STOP','PAID_START_HOLD'))
def curve(i):
    return round(max(.3,2.2-math.exp(math.log(1.9)*i/10)),6) if i<10 else .3
def pricing(cfg):
    return (.39,1.56,.0078) if cfg['group']=='stable' else price(cfg['model'])
def call(folder,meta,cfg,msg,deadline=None):
    t=meta['temperature'];model=cfg['model']
    payload=dict(messages=msg['messages'],model=model,temperature=t,stream=False,max_tokens=msg['max_tokens'],
                 thinking={'type':'disabled'},reasoning_effort='none')
    if msg.get('tools'):payload.update(tools=msg['tools'])
    data=serial(payload)
    if len(data)>750000 or held():raise RuntimeError('hold or oversize')
    if deadline and time.monotonic()>=deadline:raise TimeoutError('wall')
    journal=folder/'physical.jsonl'
    a,b,c=pricing(cfg)
    factor=peak()
    row=dict(meta,experiment=H.name,uid=uuid.uuid4().hex,provider='RelayCore',endpoint='https://'+route.HOST+CHAT,
        group=cfg['group'],requested=model,returned=None,version=None,snapshot=None,fingerprint=None,request_id=None,
        max_tokens=payload['max_tokens'],thinking='disabled',reasoning_effort='none',body_sha=sha(data),started=now(),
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
            if x.get('model')!=model:raise ValueError('model mismatch')
            if x.get('temperature')is not None and abs(float(x['temperature'])-t)>0.0001:raise ValueError('temperature mismatch')
            ch=x['choices'][0];m=ch['message'];tc=m.get('tool_calls')or[];text=m.get('content')or''
            # The relay can supply reasoning tokens despite disabled. No resampling
            # by answer style. Keep the full billed completion in ALL arm totals.
            rt=(u.get('completion_tokens_details')or{}).get('reasoning_tokens')
            trace=m.get('reasoning_content')or m.get('reasoning')
            row.update(reasoning_tokens=rt,reasoning_present=bool(trace or rt),reasoning_field=bool(trace))
            if rt is not None and (type(rt)is not int or not 0<=rt<=o):raise ValueError('invalid reasoning counters')
            if (trace or rt) and not cfg.get('account_reasoning'):raise ValueError('thinking on')
            if o>payload['max_tokens'] or o>len(text.encode())+len(serial(tc))+15+max(rt or 0,len(serial(trace))if trace else 0):raise ValueError('unexplained output')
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

