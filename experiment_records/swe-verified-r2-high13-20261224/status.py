from pathlib import Path as P
import collections,json,datetime,time
C=collections.Counter
def rd(f):return json.loads(P(f).read_bytes()) if P(f).is_file() else {}
def rows(f):return [json.loads(x) for x in f.read_bytes().splitlines(keepends=True) if x.endswith(b'\n')] if f.is_file() else []
s=rd('state.json'); plan=rd('design.json')
z=C();temps=C();v=C();errors=C();live=[];recs=C();tasks=set();bad=[];pst=C()
for k,n,a in plan['jobs']:
 ds=sorted((P('runs')/k/str(n)/a).glob('attempt-*'))
 if not ds:z['pending']+=1;continue
 if a!='high' or sum((d/'official.json').exists() for d in ds)>1:bad.append('bad allocation')
 for d in ds:
  ph=rows(d/'physical.jsonl')
  recs['tools']+=len(rows(d/'audit/device/tools.jsonl'))
  if ph:
   assert rd(d/'audit/isolation.json')['solver']['cache_empty'] and rd(d/'audit/isolation.json')['solver']['readonly']
   assert ph[0]['initial_sha']==plan['initial'][k+'/'+a]
  for r in ph:
   if r['event']=='start':recs['started']+=1;continue
   if r['event']=='error':errors[r.get('error','')[:40]]+=1
   if not r.get('posted'):continue
   recs[r['event']]+=1
   if r.get('unknown'):recs['unknown']+=1
   recs['known_tokens']+=r.get('tokens',0)
   temps[r['role'],r['temperature']]+=1
   v[r['requested'],r.get('returned'),r.get('fingerprint'),r.get('snapshot'),r.get('version'),r['route']['peer'],r['route']['fallback']]+=1
   if r['event']=='ok' and r['role']=='solver':tasks.add(r['task'])
   if r['temperature']!=(1.3 if r['role']=='solver' else .3) or r['arm']!='high' or r['route']['peer']!='offline-peer-8.invalid' or r['route']['fallback']:bad.append('drift')
 d=ds[-1]
 if (d/'official.json').is_file():
  g=rd(d/'official.json');z['scored']+=1;z['pass']+=g['score'];pst[g['task'],g['score']]+=1
 elif (d/'assessment-error.json').exists() or (d/'interruption.json').exists():z['fail']+=1
 elif (d/'solved.json').exists():z['grading']+=1
 else:z['running']+=1;live.append((k[:4],n,ph[-1]['step'] if ph else None,len(rows(d/'audit/device/tools.jsonl'))))
print(datetime.datetime.now().astimezone().isoformat(),s.get('phase'),P('/proc',str(s.get('pid')),'cwd').resolve()==P.cwd(),rd('HOLD').get('reason'),z)
print('live',live,'task count',len(tasks),recs)
print('v',v,'temps',temps,'err',errors,'alarm',bad[:2],pst)
