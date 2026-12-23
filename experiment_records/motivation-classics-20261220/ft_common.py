"""Four-arm SWE study. Shared temperature policy, metering and real transport gate."""
import concurrent.futures as cf
import importlib.util
import itertools
import math
import os
import re
import threading
import time
from pathlib import Path

import wire
from wire import ROOT, Fault, Budget, log, now, read, save, serial, sha, redact

B = ROOT / 'fourtemp-20261221'
ARMS = ('fixed','high','linear','delta')
PROFILES = {
    'normal': dict(model='deepseek-v4.1-flash-1214',group='normal',account_reasoning=True),
    'stable': dict(model='deepseek-v4.1-flash',group='stable',account_reasoning=True),
}
CFG = PROFILES[os.environ.get('FT_PROFILE','stable')]
DEEP = ROOT.parent/'ead-v4-dsh-deepseek-25-20261220'/'deep.py'
assert sha(DEEP.read_bytes()) == '211bad047eb04172e389d680c4fd970e76cf8af601e997d8051f7d2146b0206a'
_spec = importlib.util.spec_from_file_location('ft_deep', DEEP)
deep = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(deep)
deep.H = B
os.umask(0o077)
POOL = threading.BoundedSemaphore(8)
def held():
    return any((p/k).exists() for p in [B,ROOT] for k in ('HOLD','STOP','USER-STOP','PAID_START_HOLD'))
deep.held = held

def temperature(arm, step):
    if arm not in ARMS or type(step) is not int or step < 0:
        raise ValueError('invalid policy key')
    if arm == 'linear':
        return max(30,120-9*step)/100
    return 1.0 if arm == 'high' else 0.3

def pause(why):
    save(B/'HOLD',dict(at=now(),reason=redact(why)))

def entries(p):
    if p.is_file():
        for line in p.read_bytes().splitlines():
            yield wire.json.loads(line)

class Client:
    def __init__(self,folder,arm,task,config,deadline=None,cap=50):
        assert config == CFG
        self.folder,self.arm,self.task,self.deadline,self.cap = Path(folder),arm,task,deadline,cap
        self.folder.mkdir(parents=True,exist_ok=True)
        self.journal = self.folder/'physical.jsonl'
        charges={}
        for r in entries(self.journal):
            charges[r['uid']] = r.get('charge',r['reserve'])
        self.spent=sum(charges.values())

    def ask(self,messages,t,index,role='solver',limit=4096):
        if role!='temperature_check':
            assert t == (temperature(self.arm,index) if role in ('solver','probe') else .3)
        msg=dict(messages=messages,max_tokens=limit)
        n=len(serial(msg))
        if n>720000:
            raise Budget('request too large')
        a,b,_=deep.pricing(CFG)
        reserve=(max(128000,n+8192)*a+limit*b)*2/1e6
        sent=0
        body=None
        for attempt in range(1,9):
            if attempt>1:
                time.sleep(min(12,2**(attempt-1)))
            with POOL:
                if held():
                    raise Fault('held')
                if self.spent+reserve>self.cap:
                    raise Budget('budget exhausted')
                if self.deadline and time.monotonic()>=self.deadline:
                    raise Budget('2h runtime exhausted')
                meta=dict(arm=self.arm,task=self.task,temperature=t,step=index,role=role,
                          attempt=attempt,trial=str(self.folder.relative_to(B)),benchmark='SWE-Verified')
                result,r=deep.call(self.folder,meta,CFG,msg,self.deadline)
            if body is None: body=r['body_sha']
            assert r['body_sha']==body
            self.spent+=r['charge']
            if result:
                return result['content']
            err=r.get('error','unknown')
            if err in ('model mismatch','unexpected CDN','temperature mismatch') or r.get('http') in (401,402,403):
                pause(err)
                raise Fault(err)
            if r.get('http')==400 and 'The request is invalid.' not in err:
                raise Fault(err)
            sent+=int(r.get('posted',False))
            if sent>=4 or attempt-sent>=4 or (r.get('http')==400 and sent>=2):
                break
        raise Fault(err)

def route_check():
    for i in range(4):
        try:
            conn,proof=wire.route.connect()
            assert conn.sock.getpeername()[0]==proof['peer'] and not conn.auto_open and not proof['fallback']
            conn.close()
            log(B/'routes.jsonl',proof)
            print(now(),'TLS pinned',proof['peer'],[o['city'] for o in proof['origins']],flush=True)
            return proof
        except (OSError,ValueError,wire.http.client.HTTPException):
            if i==3:raise
            time.sleep(2**i)

def qualify():
    from bank import singleton
    lock=singleton('fourtemp-check')
    B.mkdir(exist_ok=True)
    if (B/'qualified.json').exists():
        print(read(B/'qualified.json'))
        return
    assert not held()
    proof=route_check()
    d=B/('qualification-'+CFG['group'])
    msgs=[dict(role='system',content='Give ONLY the list in lower case with spaces, no explanation.'),
          dict(role='user',content='Invent eight unrelated five-letter English nouns to illustrate a vocabulary lesson. Avoid names.')]
    def test(pair):
        i,t=pair
        sub=d/f'{i:02d}-{t}'
        if not (sub/'result.json').is_file():
            client=Client(sub,'health','temperature',CFG,cap=.5)
            s=client.ask(msgs,t,i,'temperature_check',128)
            save(sub/'result.json',dict(t=t,words=re.findall('[a-z]+',s.lower())[:8]))
        return read(sub/'result.json')
    with cf.ThreadPoolExecutor(4) as pool:
        rows=list(pool.map(test,[(i,t) for i in range(8) for t in ((.3,1.) if i%2 else (1.,.3))]+[(8,1.2),(9,.75)]))
    def stats(t):
        words=[set(r['words']) for r in rows if r['t']==t]
        return dict(unique=len(set.union(*words)),overlap=sum(len(a&b) for a,b in itertools.combinations(words,2))/math.comb(len(words),2))
    lo,hi=stats(.3),stats(1.)
    calls=[r for p in d.glob('*/physical.jsonl') for r in entries(p) if r['event']=='ok']
    result=dict(at=now(),cfg=CFG,peer=proof['peer'],model=sorted({r['returned'] for r in calls}),
                snapshots=sorted({str(r.get('snapshot')) for r in calls}),versions=sorted({str(r.get('version')) for r in calls}),
                fingerprints=sorted({str(r.get('fingerprint')) for r in calls}),reasoning=sum(r['reasoning_present'] for r in calls),
                source=sha(Path(__file__).read_bytes()),successes=len(calls),low=lo,high=hi)
    print(result,flush=True)
    save(d/'result.json',result)
    if len(calls)!=18 or hi['unique']<=lo['unique'] or hi['overlap']>=lo['overlap']:
        raise Fault('temperature response inconclusive')
    save(B/'qualified.json',result)

if __name__=='__main__':
    qualify()
