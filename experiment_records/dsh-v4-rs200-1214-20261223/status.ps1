# Read-only audit. Run from PowerShell with the usual surf3-new SSH alias.
$script = @'
cd /mnt/data3/surf3/motivation-classics-20261220/dsh-v4-rs200-1214-20261223 || exit 2
date -Is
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
w=P('recovery/pid')
if w.is_file():
 pid=int(w.read_text())
 print('continuation pid',pid,'alive',P('/proc',str(pid)).is_dir(),'taken over',P('recovery/active.json').exists())
plan=read('design.json')
assert len(plan['jobs'])==150 and len(plan['points'])==5 and plan['repeats']==10 and plan['turns']==200 and plan['id']==state['plan']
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
   assert r['plan']==plan['id'] and r['arm']==a and r['provider']=='RelayCore' and r['requested']=='deepseek-v4.1-flash-1214'
   assert r['temperature']==(plan['temperature'][a]if r['role'] in ('agent','solver','chat','main','default','completion')else .3)
   assert r['thinking']=='disabled' and r['endpoint']=='https://api-cn.relaycore.cn/v1/chat/completions'
   if r.get('route'):assert r['route']['peer']=='86.53.207.207' and not r['route']['fallback']
   latest[r['uid']]=r
 dev=d/'audit/device';i=dev/'identity.json'
 if i.exists():
  rec=read(i)
  assert rec.get('source')==(plan['v4'] if a=='delta_v4' else None) and rec['solverTemperature']==plan['temperature'][a]
  assert rec['observations']==next(x['observations']for x in read('offline-check.json')['checks']if x['point']==pt)
  assert rec['memory']==(plan['memory'][rec['task']]['sha'] if a=='rb' else None)
  seen[a]+=1
 if (d/'official.json').exists():
  g=read(d/'official.json');sol=read(d/'solved.json')
  assert [g['point'],g['repeat'],g['arm']]==[pt,n,a] and g['plan']==plan['id'] and g['patch_sha256']==sol['patch_sha']==hashlib.sha256((d/'workspace.diff').read_bytes()).hexdigest()
  assert sol['turns']<=200 and g['score'] in (0,1)
  scored[pt,n,a]=g['score'];term[a,sol['status']]+=1
 elif (d/'interruption.json').exists() or (d/'assessment-error.json').exists():stages[a,'interruption']+=1
 elif (d/'solved.json').exists():stages[a,'grading']+=1
 else:stages[a,'working']+=1
 acts=sum(1 for e in lines(dev/'tools.jsonl'))
 actions[a]+=acts
 if acts:by[a]+=1
ok=Counter();err=Counter();models=Counter();ts=Counter();pending=0;probes=Counter();roles=Counter()
for r in latest.values():
 if r['event']=='start':pending+=1;continue
 if r['event']=='error':
  err[r['role'],r.get('http'),str(r.get('error'))[:140]]+=1;continue
 models[r.get('requested'),r.get('returned'),r.get('version'),r.get('snapshot'),r.get('fingerprint'),r.get('echo'),r.get('route',{}).get('peer')]+=1
 ok[r['arm']]+=1
 if r['arm']=='probe':probes[r['temperature']]+=1
 else:roles[r['arm'],r['role'],r['temperature']]+=1
 if r['role'] in ('agent','solver','chat','main','default','completion'):
  assert r['step']<200
  steps[r['arm']]=max(steps[r['arm']],r['step']+1)
  ts[r['temperature']]+=1
print('ok',ok,'inflight',pending,'errors',err.most_common(4))
print('temperatures',ts,'max rounds',steps,'verified identities',seen)
print('branches with tools',by,'tools',actions,'status',stages)
print('probes',probes,'roles',roles)
print('versions',models.most_common(7))
print('transport',Counter((r.get('stream'),r.get('mode'),r.get('event'))for r in latest.values()))
unknown=[r for r in latest.values() if r.get('unknown')]
print('unknown charges',len(unknown),'reserved CNY',round(sum(r['reserve']for r in unknown),6),'DO NOT add to bound twice')
paired=[(p['id'],n)for p in plan['points']for n in range(10) if all((p['id'],n,a) in scored for a in plan['arms'])]
for a in plan['arms']:
 vals=[v for j,v in scored.items() if j[2]==a]
 print(a,'passed/scored',sum(vals),len(vals),'paired',sum(scored[x,n,a]for x,n in paired),len(paired))
print('ended',term)
PY
exit $?
# End
'@
$script.Replace("`r","") | ssh -o BatchMode=yes -o ConnectTimeout=12 -o StrictHostKeyChecking=yes surf3-new 'bash -s'
if ($LASTEXITCODE -ne 0) {throw 'Status failed'}
