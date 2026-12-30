from pathlib import Path as P
from collections import Counter
import json,time,datetime
def read(p):return json.loads(P(p).read_bytes())
def lines(p):return [json.loads(l) for l in p.read_bytes().splitlines(keepends=True) if l.endswith(b'\n')] if p.exists() else []
p=read('design.json');s=read('state.json');assert p['id']==s['plan']==read('launched.json')['plan']
print(datetime.datetime.now(datetime.timezone(datetime.timedelta(hours=8))).isoformat(),P('/proc',str(s['pid']),'cwd').resolve()==P.cwd(),s['phase'],len(s.get('active',[])),s.get('pending'),s.get('failed'),s.get('arms'))
print('trace',[(st,read(st).get('reason','')) for st in ('HOLD','USER-STOP','STOP','DRAIN') if P(st).exists()])
t=Counter();a=Counter();info=Counter();profiles=Counter();ret=Counter();errs=Counter();cost=0
for key,n,arm in p['jobs']:
 f=P('runs')/key/str(n)/arm
 ds=sorted(f.glob('attempt-*'))
 assert sum((d/'official.json').exists() for d in ds)<=1
 if not ds:continue
 for d in ds:
  ph=lines(d/'physical.jsonl');eff=[r for r in ph if r['event']!='start']
  t['physical']+=len(eff); t['started']+=sum(r['event']=='start' for r in ph)
  t['iso']+=int((d/'audit/isolation.json').exists())
  t['tools']+=len(lines(d/'audit/device/tools.jsonl'))
  t['initial_match']+=int(bool(ph) and ph[0].get('initial_sha')==p['initial'][key+'/'+arm])
  for r in eff:
   t['unknown']+=int(bool(r.get('unknown')));cost+=r.get('charge',0)
   t['tokens']+=r.get('tokens',0)
   info[(r['endpoint'],r.get('requested'),r.get('returned'),r.get('version'),r.get('snapshot'),r.get('fingerprint'),(r.get('route') or {}).get('peer'),(r.get('route') or {}).get('fallback'),r.get('thinking'))]+=1
   profiles[(arm,r['role'],r['temperature'])]+=1
   if r['event']=='ok':ret[(arm,bool(r.get('request_id')))]+=1
   else:errs[(arm,r.get('http'),r.get('error','')[:70])]+=1
  if (d/'interruption.json').exists():errs[('branch',read(d/'interruption.json')['error'][:110])]+=1
  if (d/'official.json').exists():a[(arm,read(d/'official.json')['score'])]+=1
print(t,round(cost,4),a);print(info);print(profiles);print(ret,errs)
