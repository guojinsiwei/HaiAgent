from pathlib import Path as P
import collections,json,datetime,time
C=collections.Counter
def rd(f):return json.loads(P(f).read_bytes()) if P(f).is_file() else {}
def rows(f):return [json.loads(x) for x in f.read_bytes().splitlines(keepends=True) if x.endswith(b'\n')] if f.is_file() else []
s=rd('state.json'); plan=rd('design.json');v=rd('verified.json')
import hashlib
assert plan['id']==v['plan']==hashlib.sha256(json.dumps({k:x for k,x in plan.items() if k!='id'},sort_keys=True,separators=(',',':'),ensure_ascii=False,allow_nan=False).encode()).hexdigest()
assert plan['experiment']=='swe-verified-r2-extra20-20261225'
assert len(plan['jobs'])==len(set(map(tuple,plan['jobs'])))==300 and len(plan['points'])==20 and plan['repeats']==5
assert set(map(tuple,plan['jobs']))=={(q['id'],n,a) for q in plan['points'] for n in range(5) for a in ('delta_v4','high','rb')}
assert plan['temperature']==dict(delta_v4=1.2,rb=1.2,high=1.3)
handoff={tuple(r['job']) for r in rd('handoff.json').get('retry',[])}
arms={a:C() for a in plan['arms']};calls=C();models=C();temp=C();errors=C();closed=C();live=[];alerts=[]
for k,n,a in plan['jobs']:
 ds=sorted((P('runs')/k/str(n)/a).glob('attempt-*'))
 c=arms[a]
 if not ds:c['pending']+=1;continue
 assert sum((d/'official.json').is_file() for d in ds)<=1
 for d in ds:
  ph=rows(d/'physical.jsonl')
  if ph:
   assert ph[0]['initial_sha']==v['inputs'][k+'/'+a]
   ident=rd(d/'audit/device/identity.json');mask=rd(d/'audit/isolation.json')['solver']
   assert ident['observations']==v['observations'][k] and mask['cache_empty'] and mask['readonly']
  c['tools']+=len(rows(d/'audit/device/tools.jsonl'))
  for r in ph:
   if r['event']=='start':calls['start']+=1;continue
   if r.get('error'):errors[a,r['error'][:45]]+=1
   if not r.get('posted'):continue
   calls['posted']+=1
   if r.get('unknown'):calls['unknown']+=1
   rt=r.get('route',{})
   if rt.get('peer')!='offline-peer-8.invalid' or rt.get('fallback') is not False or len(rt.get('origins',[]))!=2:alerts.append('route')
   if r['plan']!=plan['id'] or r['arm']!=a or r['temperature']!=(plan['temperature'][a] if r['role']=='solver' else .3):alerts.append('temperature')
   if r['endpoint']!='https://api.deepseek.com/v1/chat/completions' or r['requested']!='deepseek-flash' or r.get('done') and (r.get('returned')!='deepseek-flash' or r.get('fingerprint')!=plan['fingerprint_reference']):alerts.append('model')
   models[(a,r['requested'],r.get('returned'),r.get('version'),r.get('snapshot'),r.get('fingerprint'))]+=1
   temp[a,r['role'],r['temperature']]+=1
   if r['event']=='ok':c['replies']+=1
   c['known_tokens']+=r.get('tokens',0)
 d=ds[-1];g=rd(d/'official.json')
 if g:
  assert [g['point'],g['repeat'],g['arm']]==[k,n,a] and g['plan']==plan['id'] and g['score'] in (0,1)
  c['scored']+=1;c['passed']+=g['score'];continue
 if (d/'interruption.json').exists() or (d/'assessment-error.json').exists():
  if (k,n,a) in handoff and len(ds)==1:
   c['queued_retry']+=1
   continue
  c['interrupted']+=1;closed[(a,(rd(d/'interruption.json') or rd(d/'assessment-error.json'))['error'][:55])]+=1;continue
 if (d/'solved.json').exists():c['grading']+=1;continue
 c['running']+=1
 live.append((k[:4],n,a,ph[-1]['step'] if ph else 0,int(time.time()-(d/'physical.jsonl').stat().st_mtime) if ph else None))
print(datetime.datetime.now().astimezone().isoformat(),s.get('phase'),P('/proc',str(s.get('pid')),'cwd').resolve()==P.cwd(),rd('HOLD').get('reason'),arms)
print('live',live,'calls',calls)
print('models',models,'temps',temp,'errors',errors,'interruptions',closed,'alarms',alerts[:4])
