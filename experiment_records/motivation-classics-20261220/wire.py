"""Metered, pinned DeepSeek client. No secret in worker environments or request logs."""
import datetime as dt, hashlib, os, time, sys, http.client, re, uuid, json, threading, random
from pathlib import Path as P
import route
ROOT=P(__file__).resolve().parent
EXP=ROOT.name
CHAT='/v1/chat/completions'
MSG='/v1/messages'
ACCESS=P.home()/'.config/hld-benchmark-credentials/relaycore-dpsk-236-20261205.key'
POOL=threading.BoundedSemaphore(8)
def now():return dt.datetime.now(dt.timezone.utc).isoformat()
def serial(obj):return json.dumps(obj,sort_keys=True,separators=(',',':'),ensure_ascii=False,allow_nan=False).encode()
def sha(data):return hashlib.sha256(data).hexdigest()
def read(p):return json.loads(P(p).read_bytes())
def save(p,obj):
    p=P(p);p.parent.mkdir(mode=0o700,exist_ok=True,parents=True)
    q=p.with_name(p.name+'.tmp-'+uuid.uuid4().hex)
    with q.open('xb') as f:f.write(serial(obj))
    os.replace(q,p)
def log(p,obj):
    p=P(p);p.parent.mkdir(mode=0o700,exist_ok=True,parents=True)
    with p.open('ab') as f:f.write(serial(obj)+b'\n')
class Fault(Exception):pass
class Budget(Fault):pass
def redact(msg):
    return re.sub(r'(?i)sk-[a-z0-9_-]{8,}|bearer\s+\S+','[masked]',str(msg))[:320]
def envelope(messages,model,t,limit,path):
    opts=dict(model=model,thinking={'type':'disabled'},stream=False,temperature=t,max_tokens=limit)
    if path==CHAT:return dict(opts,messages=messages)
    return dict(opts,system='\n'.join(x['content'] for x in messages if x['role']=='system'),messages=[x for x in messages if x['role']!='system'])
def unpack(x,path):
    u=x.get('usage',{})
    if path==CHAT:
        ch=x['choices'][0];msg=ch['message'];answer=msg['content'];finish=ch['finish_reason']
        if str(msg.get('reasoning_content') or msg.get('reasoning') or '').strip() or (u.get('completion_tokens_details') or {}).get('reasoning_tokens'):raise Fault('thinking on')
        n=u['prompt_tokens'];out=u['completion_tokens']
        hit=u.get('prompt_cache_hit_tokens',(u.get('prompt_tokens_details') or {}).get('cached_tokens',0)) or 0
        miss=n-hit
    else:
        if any(y.get('type')=='thinking' for y in x['content']):raise Fault('thinking on')
        answer=''.join(y.get('text','') for y in x['content']);finish=x['stop_reason']
        miss=u['input_tokens']+(u.get('cache_creation_input_tokens') or 0)
        out=u['output_tokens'];hit=u.get('cache_read_input_tokens',0) or 0;n=hit+miss
    if not all(type(v)==int and v>=0 for v in [hit,miss,out]) or not n or not out:raise Fault('unusable token counters')
    if path==MSG and out>len((answer or '').encode())+14:raise Fault('unaccounted output tokens')
    if not isinstance(answer,str) or not answer.strip():raise Fault('empty model content')
    return answer,dict(prompt=n,completion=out,cache=hit,stop=finish)
def peak():
    h=(dt.datetime.now(dt.timezone.utc).hour+8)%24
    return 2 if 9<=h<12 or 14<=h<18 else 1
def price(model):
    return (.30,.9,.01) if model.startswith('deepseek-v4-flash') else (.20,.80,.004)
def bill(price_,stat,s):
    a,b,c=price_
    return s*((stat['prompt']-stat['cache'])*a+stat['completion']*b+stat['cache']*c)/1e6
def cap_cost(body,limit):
    return (max(128000,len(body)+2048)*.39+limit*1.56)*2/1e6
def token(group="normal"):
    access=ACCESS if group=="normal" else ACCESS.parent/"relaycore-stable-tb2-30-20261211.key"
    if access.is_symlink() or access.stat().st_mode & 0o077 or access.stat().st_uid!=os.getuid():raise Fault('invalid credential ownership or permissions')
    return access.read_text().strip()
class Client:
    def __init__(self,folder,arm,task,config,deadline=None,cap=50):
        self.root=P(folder);self.journal=self.root/'calls.jsonl'
        self.arm,self.task,self.cfg=arm,task,config
        self.deadline=deadline;self.cap=cap
        self.spent=0
        if self.journal.exists():
            start={}
            for line in self.journal.read_bytes().splitlines():
                r=json.loads(line)
                if r['event']=='start':start[r['uid']]=r['reserve']
                elif 'charge' in r:start[r['uid']]=r['charge']
            self.spent=sum(start.values())
    def ask(self,messages,t,index,role='solver',limit=4096,retries=3):
        cfg=self.cfg;path=cfg['path'];model=cfg['model']
        assert path in [CHAT,MSG] and route.HOST=='api-cn.relaycore.cn'
        group=cfg.get('group','normal')
        extra=cfg.get('extra',{})
        assert set(extra)<=set(['reasoning_effort','enable_thinking','reasoning','chat_template_kwargs'])
        data=serial(dict(envelope(messages,model,t,limit,path),**extra))
        reserve=cap_cost(data,limit)
        if len(data)>720000:raise Budget('request too large')
        for attempt in range(1,retries+2):
            if (ROOT/'HOLD').exists():raise Fault('held')
            if self.spent+reserve>self.cap:raise Budget('budget exhausted')
            if self.deadline and time.monotonic()>self.deadline:raise Budget('2h runtime exhausted')
            if attempt>1:time.sleep((2**attempt)+random.random())
            retry=False
            with POOL:
                conn=None;uid=uuid.uuid4().hex;code=0;posted=False
                stamp=dict(uid=uid,experiment=EXP,benchmark='SWE-Verified',task=self.task,arm=self.arm,role=role,step=index,attempt=attempt,
                           endpoint='https://'+route.HOST+path,provider='RelayCore',group=group,extra=extra,model_requested=model,temperature=t,thinking='disabled',
                           model_returned=None,version=None,system_fingerprint=None,request_id=None,body_sha=sha(data),max_tokens=limit)
                factor=peak()
                try:
                    conn,proof=route.connect(path=path)
                    assert conn.sock and conn.sock.getpeername()[0]==proof['peer'] and not conn.auto_open
                    conn.sock.settimeout(min(235,max(1,self.deadline-time.monotonic())) if self.deadline else 235)
                    secret=token(group)
                    headers={'Content-Type':'application/json','Connection':'close','Accept':'application/json','X-Client-Request-Id':uid}
                    if path==CHAT:headers['Authorization']='Bearer '+secret
                    else:headers.update({'x-api-key':secret,'anthropic-version':'2023-06-01'})
                    stamp.update(peer=proof['peer'],tls=conn.sock.version(),route=proof,started=now(),reserve=reserve,price_window=factor)
                    log(self.journal,dict(stamp,event='start'))
                    posted=True
                    conn.request('POST',path,data,headers)
                    resp=conn.getresponse();code=resp.status
                    stamp.update(http=code,request_id=resp.getheader('x-request-id') or resp.getheader('request-id'))
                    raw=resp.read(8388608)
                    if resp.getheader('cf-ray'):raise Fault('unexpected CDN')
                    try:x=json.loads(raw)
                    except ValueError:x={}
                    if not isinstance(x,dict):x={}
                    if code!=200:
                        er=x.get('error') or {}
                        msg=er.get('message','') if isinstance(er,dict) else ''
                        raise Fault('HTTP '+str(code)+' '+redact(str(msg).replace(secret,'[masked]')))
                    stamp.update(model_returned=x.get('model'),version=x.get('model_version') or x.get('snapshot') or resp.getheader('x-model-version'),
                                 system_fingerprint=x.get('system_fingerprint'),completion_id=x.get('id'),usage=x.get('usage'))
                    answer,stat=unpack(x,path)
                    actual=bill((.39,1.56,.0078) if group=='stable' else price(model),stat,factor)
                    if not x.get('model') or 'deepseek' not in x['model'].lower():raise Fault('model identity missing or unexpected')
                    if cfg.get('returned') and x.get('model')!=cfg['returned']:raise Fault('model drift '+redact(x.get('model')))
                    if cfg.get('version') and stamp['version']!=cfg['version']:raise Fault('version drift')
                    self.spent+=actual
                    log(self.journal,dict(stamp,event='ok',finished=now(),charge=actual,stat=stat,response_sha=sha(answer.encode())))
                    save(self.root/'exchanges'/(uid+'.json'),dict(uid=uid,body=json.loads(data),text=answer,stat=stat))
                    return answer
                except Exception as e:
                    message=redact(e)
                    reason=f'{type(e).__name__}: {message}'
                    fee=reserve if posted and (code in (0,200) or code>=500) else 0
                    self.spent+=fee
                    log(self.journal,dict(stamp,event='error',finished=now(),error=reason,charge=fee,unknown=bool(fee),posted=posted))
                    retry=code in (0,408,429,500,502,503,504,524) and not isinstance(e,AssertionError)
                finally:
                    if conn:conn.close()
            if not retry or attempt>retries:raise Fault(reason)
def check():
    out=ROOT/'preflight'
    if (out/'config.json').exists():print('checked',read(out/'config.json'));return
    trial=[(CHAT,'deepseek-flash'),(MSG,'deepseek-flash'),(MSG,'deepseek-v4.1-flash-1214')]
    for no,(path,m) in enumerate(trial):
        cfg=dict(model=m,path=path)
        c=Client(out,'preflight','protocol-only',cfg,cap=2)
        try:
            for j,t in enumerate([.3,1.2 if path==CHAT else 1.0]):
                a=c.ask([dict(role='system',content='Return exactly one short word.'),dict(role='user',content='Name a color.')],t,no*2+j,'temperature_check',48,1)
                r=json.loads(c.journal.read_bytes().splitlines()[-1])
                print(path,m,t,r['model_returned'],r['version'],r['system_fingerprint'],r['stat'],r['peer'],flush=True)
                cfg.update(returned=r['model_returned'],version=r['version'],tmax=1.2 if path==CHAT else 1.)
            save(out/'config.json',cfg);print('ready',cfg,flush=True);return
        except Exception as e:
            print(path,m,redact(e),flush=True)
            if not re.search('HTTP (400|403|404|422)|model identity missing|HTTP 405|thinking on|empty model content',str(e)):raise
    raise Fault('no valid model endpoint')
if __name__=='__main__':
    os.umask(0o077)
    check()
