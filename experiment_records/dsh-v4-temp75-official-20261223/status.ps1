# Read-only audit. Run locally.
$script = @'
cd /mnt/data3/surf3/motivation-classics-20261220/dsh-v4-temp75-official-20261223 || exit 2
python3 -B - <<'PY'
import json, collections, time, os, hashlib
from pathlib import Path as P
from collections import Counter
def read(p): return json.loads(P(p).read_bytes())
def lines(p):
 if p.exists():
  with p.open('rb') as f:
   for l in f:
    if l.strip().endswith(b'}'):yield json.loads(l)
state=read('state.json')
print(state.get('phase'),state.get('at'),'pid',state['pid'],'alive',P('/proc',str(state['pid'])).exists(),'active',len(state.get('active',[])),'pending',state.get('pending'))
print('stop markers',[(str(d),n) for d in (P('.'),P('..')) for n in ('HOLD','STOP','DRAIN','USER-STOP','PAID_START_HOLD') if (d/n).exists()])
if P('HOLD').exists():print('hold reason',read('HOLD').get('reason'))
plan=read('design.json')
assert len(plan['jobs'])==96 and len(plan['points'])==4 and plan['repeats']==6 and plan['turns']==75 and plan['id']==state['plan']
print('plan',plan['id'],plan['temperature'],plan['v4'][:12])
latest={};steps=Counter();actions=Counter();scored={};stages=Counter();term=Counter();seen=Counter()
by=Counter()
for f in P('preflight').glob('*/physical.jsonl'):
 for r in lines(f):latest[r['uid']]=r
for pt,n,a in plan['jobs']:
 ds=sorted((P('runs')/pt/str(n)/a).glob('attempt-*'))
 if not ds:continue
 d=ds[-1]
 for x in ds:
  for r in lines(x/'physical.jsonl'):
   assert r['plan']==plan['id'] and r['arm']==a and r['provider']=='DeepSeek' and r['requested']=='deepseek-flash'
   assert r['temperature']==(plan['temperature'][a]if r['role'] in ('agent','solver','chat','main','default','completion')else .3)
   assert r['thinking']=='disabled' and r['endpoint']=='https://api.deepseek.com/v1/chat/completions'
   if r.get('route'):assert r['route']['peer']=='14.29.51.120' and not r['route']['fallback']
   latest[r['uid']]=r
 dev=d/'audit/device';i=dev/'identity.json'
 if i.exists():
  rec=read(i)
  assert rec['source']==plan['v4'] and rec['solverTemperature']==plan['temperature'][a]
  assert rec['observations']==next(x['observations']for x in read('offline-check.json')['checks']if x['point']==pt)
  seen[a]+=1
 if (d/'official.json').exists():
  g=read(d/'official.json');sol=read(d/'solved.json')
  assert [g['point'],g['repeat'],g['arm']]==[pt,n,a] and g['plan']==plan['id'] and g['patch_sha256']==sol['patch_sha']==hashlib.sha256((d/'workspace.diff').read_bytes()).hexdigest()
  assert sol['turns']<=75 and g['score'] in (0,1)
  scored[pt,n,a]=g['score'];term[a,sol['status']]+=1
 elif (d/'interruption.json').exists() or (d/'assessment-error.json').exists():stages[a,'interruption']+=1
 elif (d/'solved.json').exists():stages[a,'grading']+=1
 else:stages[a,'working']+=1
 acts=sum(1 for e in lines(dev/'tools.jsonl'))
 actions[a]+=acts
 if acts:by[a]+=1
ok=Counter();err=Counter();models=Counter();ts=Counter();pending=0
for r in latest.values():
 if r['event']=='start':pending+=1;continue
 if r['event']=='error':
  err[r['role'],r.get('http'),str(r.get('error'))[:140]]+=1;continue
 models[r.get('requested'),r.get('returned'),r.get('version'),r.get('snapshot'),r.get('fingerprint'),r.get('echo'),r.get('route',{}).get('peer')]+=1
 ok[r['arm']]+=1
 if r['role'] in ('agent','solver','chat','main','default','completion'):
  assert r['step']<75
  steps[r['arm']]=max(steps[r['arm']],r['step']+1)
  ts[r['temperature']]+=1
print('ok',ok,'inflight',pending,'errors',err.most_common(4))
print('temperatures',ts,'max rounds',steps,'v4 loaded',seen)
print('branches with tools',by,'tools',actions,'status',stages)
print('versions',models.most_common(7))
paired=[(p['id'],n)for p in plan['points']for n in range(6) if all((p['id'],n,a) in scored for a in plan['arms'])]
for a in plan['arms']:
 vals=[v for j,v in scored.items() if j[2]==a]
 print(a,'passed/scored',sum(vals),len(vals),'paired',sum(scored[x,n,a]for x,n in paired),len(paired))
print('ended',term)
PY
exit $?
# End of read-only status
'@
$script.Replace("`r","") | ssh -o BatchMode=yes -o ConnectTimeout=12 -o StrictHostKeyChecking=yes surf3-new 'bash -s'
if ($LASTEXITCODE -ne 0) { throw 'Unable to validate remote state.' }
