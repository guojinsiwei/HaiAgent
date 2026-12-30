"""Read-only, physical-attempt-aware check for the 20 x 3 x 5 comparison."""
from collections import Counter
from pathlib import Path as P
from infra_tb import read,now,sha
import json,time
B=P(__file__).resolve().parent
def get(f):return read(f) if f.exists() else {}
def lines(f):
 if not f.exists():return []
 return [json.loads(s) for s in f.read_bytes().splitlines(keepends=True) if s.endswith(b'\n')]
def stats():
 plan=read(B/'design.json');proof=get(B/'verified.json')
 state=get(B/'state.json')
 c=Counter();arms={a:Counter() for a in plan['arms']};live=[];alarm=[];err=[];obs={};routes=Counter();models=Counter();roles=Counter()
 for k,n,a in plan['jobs']:
  b=arms[a];paths=sorted((B/'runs'/k/str(n)/a).glob('attempt-*'))
  if not paths:b['queued']+=1;continue
  for d in paths:
   ph=lines(d/'physical.jsonl');tools=lines(d/'audit/device/tools.jsonl')
   b['attempts']+=1
   ident=get(d/'audit/device/identity.json')
   if ident and ident['observations']!=proof['observations'][k]:alarm.append([k[:6],n,a,'history'])
   if ph and ph[0]['initial_sha']!=proof['inputs'][k+'/'+a]:alarm.append([k[:6],n,a,'initial'])
   for r in ph:
    if r['event']=='start':c['sent_or_live']+=1;continue
    if not r.get('posted'):c['unposted']+=1;continue
    routes[(r['route']['peer'],r['route']['fallback'])]+=1
    versions=tuple(r.get(key) for key in ['requested','returned','version','snapshot','fingerprint'])
    models[(a,)+versions]+=1;roles[a,r['role'],r['temperature']]+=1
    if (r.get('unknown') or not r.get('done') or not r.get('request_id') or r['route']['peer']!=plan['route'] or r['route']['fallback'] is not False
       or r['endpoint']!=plan['endpoint'] or r['thinking']!='disabled' or r['fingerprint']!=plan['fingerprint']
       or r['temperature']!=(plan['temperature'][a] if r['role']=='solver' else .3)
       or versions[:2]!=(plan['cfg']['model'],)*2):alarm.append([k[:6],n,a,'usage/config',r.get('error')])
    b['replies']+=int(r['event']=='ok');b['tokens']+=r.get('tokens',0);c['posted']+=1
   b['tools']+=len(tools)
  g=get(d/'official.json')
  if g:
   assert [g['point'],g['repeat'],g['arm']]==[k,n,a] and g['plan']==plan['id'] and not g['prior'] and not g['offline']
   assert g['patch_sha256']==sha((d/'scratch/model.patch').read_bytes()) and g['report_sha256']==sha((d/'scratch/report.json').read_bytes())
   b['graded']+=1;b['passed']+=g['score'];continue
  it=get(d/'interruption.json') or get(d/'assessment-error.json')
  if it:
   b['ungraded']+=1;err.append([k[:6],n,a,it['error'][:70]]);continue
  done=(d/'solved.json').exists()
  b['grading' if done else 'solving' if ph else 'preparing']+=1
  age=int(time.time()-(d/'physical.jsonl' if ph else d).stat().st_mtime)
  live.append([get(d/'job.json').get('task'),n,a,len(tools),ph[-1].get('step') if ph else None,age,done])
 return dict(at=now(),plan=plan['id'],phase=state.get('phase'),arms=arms,live=live,errors=err,alert=alarm[:8],count=c,
     models=[[*k,v]for k,v in models.items()],routes=[[*k,v]for k,v in routes.items()],
     by_role=[[*k,v]for k,v in roles.items()],hold=(B/'HOLD').exists(),pending=state.get('pending'),cny_bound=state.get('accounted_bound_cny'))
if __name__=='__main__':print(json.dumps(stats()))
