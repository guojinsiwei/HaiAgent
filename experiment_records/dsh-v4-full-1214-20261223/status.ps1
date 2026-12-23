# Local read-only report. Never send this script to an experiment's sealed sources.
$report = @'
cd /mnt/data3/surf3/motivation-classics-20261220 || exit 1
B=$PWD/dsh-v4-full-1214-20261223
test -s "$B/design.json" || exit 2
date -Is; cd "$B"; ps -p "$(cat dispatch.pid)" -o pid,etime,cmd; cat state.json; if test -e HOLD;then cat HOLD;fi; tail -1 start.log| cut -c1-300
python3 -B - <<'PY'
import time,json,collections,hashlib
from pathlib import Path
from collections import Counter,defaultdict
from datetime import datetime,timezone,timedelta
get=lambda f:json.loads(f.read_bytes())
b=Path('runs');p=get(Path('design.json'));s=get(Path('state.json'));A=p['arms']
def lines(f):
 for l in f.read_bytes().splitlines():
  try:yield json.loads(l)
  except:pass
if s.get('next_check_epoch'):print('next',datetime.fromtimestamp(s['next_check_epoch'],timezone(timedelta(hours=8))).isoformat())
c={}; gold={};bad=Counter(); agg=Counter();tm=0;errs=Counter();terms=Counter();pend=Counter();flag=Counter()
for f in b.rglob('physical.jsonl'):
 for t in lines(f):c[t['uid']]=t
 tm=max(tm,f.stat().st_mtime)
by=Counter()
for t in c.values():
 if t.get('tokens'):by[t['branch']]+=t['tokens']
 if t['event']=='error':errs[t.get('http'),t.get('error')]+=1
print("restart",Counter(j[2] for j in p["restart_from_seed"]),"disrupted",len(p["interrupted"]),"unstarted",len(p["unstarted"]))
prior=Path('../dsh-v4-fork-1214-20261223')
for rec in p['inherited']:
 d=prior/rec["directory"]
 assert all(hashlib.sha256((d/name).read_bytes()).hexdigest()==digest for name,digest in rec['hashes'].items())
 g=get(d/'official.json'); sol=get(d/'solved.json')
 assert g['plan']==p['previous'] and sol['status']=='Submitted' and sol['limit']==None
 gold[tuple(rec['job'])]=g['score'],get(d/'meter.json')['tokens'],sol['observations']
print("inherited",len(gold),"successful",sum(t[0] for t in gold.values()))
for f in b.rglob('official.json'):
 d=f.parent
 g=get(f); r=get(d/'solved.json');j=g['point'],g['repeat'],g['arm']
 assert g['plan']==p['id'] and j not in gold and g['score']in(0,1)and g['patch_sha256']==r['patch_sha']==hashlib.sha256((d/'workspace.diff').read_bytes()).hexdigest()
 gold[j]=g['score'],by[str(d)],r['observations']; terms[g['arm'],r['status']]+=1
cap=Path('turns200/policy.json')
if cap.exists():
 limits=get(cap)
 assert limits['parent']==p['id'] and limits['turns']==200
 recovery=Path('turns200/repair-manifest.json')
 if recovery.exists():
  print('native solver cap',limits['turns'],'original recovery roster',len(get(recovery)['jobs']))
  print('repair process',s.get('phase'),s.get('pid'),'snapshot age seconds',round(time.time()-Path('state.json').stat().st_mtime))
 else:
  watch=get(Path('turns200/watch.json'))
  print('solver turn cap',limits['turns'],'watch',watch['at'],'control errors',watch['errors'])
 print('authoritative scores',len(gold),'scheduler snapshot',s.get('scored'))
 for f in b.rglob('turns200-stop.json'):
  d=f.parent
  print('live cutover',d,'admitted',get(f)['turns'],'score',get(d/'official.json')['score'] if (d/'official.json').is_file() else 'pending')
 for j in s.get('active',[]):
  d=sorted((b/j[0]/str(j[1])/j[2]).glob('attempt-*'))
  if d:
   f=d[-1]/'audit/host-ledger.jsonl'
   if f.exists(): print('active',j,sum(t['event']=='request' and t['role'] in limits['roles'] for t in lines(f)))
queued_repairs=[]
repairs={tuple(row['job']):row['interruptions'] for row in get(Path('turns200/repair-manifest.json'))['jobs']} if Path('turns200/repair-manifest.json').exists() else {}
for extra in Path('turns200').glob('precap-*.json'):
 row=get(extra)['verified']
 assert row['plan']==p['id'] and tuple(row['job']) not in repairs
 repairs[tuple(row['job'])]=row['interruptions']
for f in b.rglob('interruption.json'):
 t=get(f)
 if (f.parent/'official.json').is_file() or f.parent!=sorted(f.parent.parent.glob('attempt-*'))[-1]:continue
 if hashlib.sha256(f.read_bytes()).hexdigest() in repairs.get(tuple(t['job']),[]):
  queued_repairs.append(t['job'])
  continue
 bad[t['error']]+=1
print('awaiting approved restart',queued_repairs)
for f in b.rglob('assessment-error.json'):bad[get(f)['error']]+=1
for f in b.rglob('identity.json'):
 t=get(f);flag[t['arm'],str(t.get('source'))[:12]]+=1
for f in b.glob('*/*/delta_v4/attempt-*/audit/device/kz/*.jsonl'):
 for t in lines(f):agg[t.get('event')]+=1
groups=defaultdict(list)
for (k,i,a),v in gold.items():groups[k,i].append(a)
pairs={ki:[gold[ki+(a,)] for a in A] for ki,v in groups.items() if set(v)==set(A)}
print('A',A,'total',len(gold),'paired',len(pairs),'matches',sum(len({t[2] for t in v})==1 for v in pairs.values()),'terminations',terms)
for x,a in enumerate(A):
 vals=[v for j,v in gold.items()if j[2]==a];paired=[v[x]for v in pairs.values()]
 print(a,[(len(v),sum(w[0] for w in v),sum(w[1] for w in v))for v in [vals,paired]])
print('points')
for pt in p['points']:
 vals=[v for ki,v in pairs.items() if ki[0]==pt['id']]
 print(pt['task'],len(vals),[sum(v[i][0]for v in vals)for i in range(3)])
print('wins',Counter(tuple(w[0]for w in v)for v in pairs.values()))
print("max solver decisions",{a:max([0]+[t['step']+1 for t in c.values()if t['role']=='solver'and t['arm']==a and t['event']=='ok']) for a in A})
print('attempts',flag,'latest interrupted',bad.most_common(5),'all historical response errors',errs.most_common(5))
print('recent seconds',round(time.time()-tm),'requests',Counter(t['event']for t in c.values()),'roles',Counter(t['role']for t in c.values() if t['event']=='ok'and t['arm']=='delta_v4'))
print('planner',[(k,v) for k,v in agg.items()if k in ('semantic_route_switched','semantic_route_selected','semantic_route_action','semantic_planner_unavailable')])
print('model',Counter((t['arm'],t['returned'],t.get('version'),t.get('snapshot'),t.get('fingerprint'),t.get('route',{}).get('peer'))for t in c.values() if t['event']=='ok').most_common(6))
print('mini_stop',Path('../rollout-single-1214-20261222/USER-STOP').exists())
PY
exit $?
# End of report
'@
$report.Replace("`r", "") | ssh -o BatchMode=yes -o ConnectTimeout=12 -o StrictHostKeyChecking=yes surf3-new 'bash -s'
if ($LASTEXITCODE -ne 0) { throw "Remote status failed ($LASTEXITCODE)" }
