"""Restricted I/O and accounting helpers for this TB2.1 campaign only."""
import datetime as dt, hashlib, os, re, uuid, json
from pathlib import Path as P
import route
ROOT=P(__file__).resolve().parent.parent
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
def peak():
    h=(dt.datetime.now(dt.timezone.utc).hour+8)%24
    return 2 if 9<=h<12 or 14<=h<18 else 1
def bill(price_,stat,s):
    a,b,c=price_
    return s*((stat['prompt']-stat['cache'])*a+stat['completion']*b+stat['cache']*c)/1e6
