"""Single writer for one independent SWE-Gym stratum, no training or online evaluation."""
from foundation import *
from collections import Counter
import subprocess
from decision_feedback import _ERRORS

def select():
 # Select only by prior history and read-only evidence. No outcome from this comparison enters the ranking.
 verified=[prior(f.parent.parent.name) for f in sorted((B/'priors').glob('*/audit/official.json'))]
 def rank(p):
  hits=p['source']['blockers']
  return (not p['source']['other_pass'],len(hits)<2,not any(k in ('miss','read_error') for n,k in hits),
          abs(len(p['records'])-10),len(serial(p['records'])),p['id'])
 pts=[];cnt=Counter()
 while len(pts)<20:
  p=min((q for q in verified if q not in pts),key=lambda q:(cnt[q['task'].split('__')[0]],*rank(q)))
  pts.append(p);cnt[p['task'].split('__')[0]]+=1
 require(len(set(x['task'] for x in pts))==20 and len(cnt)>=8,'selection')
 return pts

def validate(plan):
 require(len(plan['points'])==20 and len(plan['jobs'])==300 and len(set(map(tuple,plan['jobs'])))==300,'cohort size')
 expect={(pt['id'],n,arm) for pt in plan['points'] for n in range(5) for arm in ARMS}
 require(set(map(tuple,plan['jobs']))==expect and plan['workers']==8 and plan['api_slots']==4 and plan['samples']==1,'schedule')
 require(plan['fingerprint']==FINGERPRINT and plan['temperature']==TEMPS and plan['cfg']==CFG,'provider')
def folder(j,i):
 k,n,a=j
 return B/'runs'/k/str(n)/a/('attempt-%02d'%i)

def accounted(d,j,plan):
 data=host.lines(d/'physical.jsonl');opened={};seen=set();cost=[];tokens=0
 m=read(d/'meter.json');identity=read(d/'job.json')
 for row in data:
  require(row['plan']==plan['id'] and row['trial']==identity['id'] and row['arm']==j[2] and row['task']==identity['task']
    and row['phase']=='formal' and row['point']==j[0] and row['repeat']==j[1] and row['attempt']==identity['attempt'],'request provenance')
  uid=row['uid']
  if row['event']=='start':
   require(uid not in seen,'duplicate request');opened[uid]=row;seen.add(uid);continue
  if row.get('posted'):
   start=opened.pop(uid)
   require(start['body_sha']==row['body_sha'] and start['physical']==row['physical'] and row['request_id'] and row.get('done')
     and row.get('http')==200 and row['endpoint']==plan['endpoint'] and row['route']['peer']==plan['route']
     and row['route']['fallback'] is False and len(row['route']['origins'])==2 and row['requested']==row['returned']==CFG['model']
     and row['fingerprint']==FINGERPRINT and row['thinking']=='disabled'
     and row['temperature']==(TEMPS[j[2]] if row['role'] in gate.SOLVER else AUX),'transport or model')
  else:require(not row['charge'] and row['event']=='error','non-post')
  require(not row.get('unknown') and row['physical']==len(cost)+1,'unknown or missing')
  tokens+=row.get('tokens',0);cost.append(row['charge'])
 require(not opened and not m['offline'] and m['tokens']==tokens and math.isclose(math.fsum(cost),m['spent'],abs_tol=1.e-8) and
         0<m['physical']==len(cost)<=400 and m['solver']<=200,'request accounting')
 return data[-1]

def runone(j,i):
 k,n,a=j;pt=points[k];d=folder(j,i)
 d.mkdir(parents=True,exist_ok=False)
 item=job(plan,pt,a,n,i,'formal');save(d/'job.json',item)
 try:
  r=host.run(d,pt,item,mem[pt['task']] if a=='rb' else None)
  g=read(d/'audit/official.json')
  require(g['point']==k and g['id']=='swegym:'+pt['task'] and g['score']==r['score'] in (0,1)
     and not g['offline'] and not g['prior'] and g['report_sha256']==sha((d/'scratch/report.json').read_bytes())
     and g['patch_sha256']==sha((d/'scratch/model.patch').read_bytes())
     and r['observations']==proof['observations'][k] and r['history']==sha(serial(pt['records'])),'grade mismatch')
  accounted(d,j,plan)
  save(d/'official.json',dict(g,arm=a,repeat=n,attempt=i,plan=plan['id'],termination=r['status'],at=now()))
  return 'scored',r['score'],False
 except Exception as e:
  error=redact(e) or type(e).__name__
  solved=(d/'solved.json').is_file()
  eligible=False
  if i==1 and not solved and not gate.held() and not (d/'audit/official.json').exists() and (d/'meter.json').exists():
   try:
    m=read(d/'meter.json')
    last=accounted(d,j,plan)
    eligible=bool(m['failed'] and m['error'] in set(_ERRORS)|{'repeated invalid tool JSON'}
        and last.get('error') in _ERRORS and last.get('posted') and last.get('tokens') and last['role'] in gate.SOLVER|{'compaction'})
   except Exception:pass
  save(d/('assessment-error.json' if solved else 'interruption.json'),dict(at=now(),error=error,eligible=eligible,job=j,
       attempt=i,plan=plan['id'],stack=[[Path(x.filename).name,x.lineno] for x in traceback.extract_tb(e.__traceback__)]))
  print(now(),'review',pt['task'],a,n,i,error,flush=True)
  return 'ungraded',None,eligible

def dispatch():
 q=collections.deque((j,1) for j in plan['jobs']);active={};retry=[];bad=[];scored=0;wins=Counter();arms=Counter()
 def state(phase):
  save(B/'state.json',dict(phase=phase,pid=os.getpid(),plan=plan['id'],at=now(),pending=len(q),
    active=list(active.values()),scored=scored,passed=wins,graded=arms,review=bad,scheduled_repair=len(retry),
    accounted_bound_cny=gate.spent()))
 with cf.ThreadPoolExecutor(8) as ex:
  for phase in ('initial','repair'):
   if phase=='repair' and q:
    import decision_feedback
    decision_feedback.install()
   while q or active:
    while q and len(active)<8 and not gate.held():
     j,i=q.popleft()
     require(not folder(j,i).exists() and not (folder(j,1)/'official.json').exists(),'duplicate')
     if i==2:require(read(folder(j,1)/'interruption.json')['eligible'],'not recoverable')
     active[ex.submit(runone,j,i)]=(j,i)
    state(phase)
    if not active:break
    done,_=cf.wait(active,timeout=8,return_when=cf.FIRST_COMPLETED)
    for fu in done:
     j,i=active.pop(fu);status,reward,ok=fu.result()
     log(B/'events.jsonl',dict(job=j,attempt=i,status=status,score=reward,retry=ok,at=now()))
     if status=='scored':
      scored+=1;arms[j[2]]+=1;wins[j[2]]+=reward
     elif ok:retry.append(j)
     else:bad.append(j)
    if scored==0 and len(bad)>=3 and not gate.held():gate._halt('startup failures')
   if q or gate.held():break
   if phase=='initial':
    save(B/'handoff.json',dict(at=now(),plan=plan['id'],retry=retry,quarantine=bad))
    q.extend((j,2) for j in retry);retry=[]
  state('complete' if scored==300 else 'needs_review')
  save(B/'finish.json',read(B/'state.json'))

def main(mode):
 global plan,mem,points,proof
 handles=lock()
 require(not (B/'runs').exists() and not (B/'started.json').exists(),'launched')
 pp=B/'design.json'
 if mode=='validate':
  require(not (B/'verified.json').exists(),'already verified')
  pts=select()
  plan,mem=build(pts)
  validate(plan)
  if pp.exists():require(read(pp)==plan,'plan mismatch')
  else:save(pp,plan)
  gate.initialize(plan)
  print(now(),'validating',plan['id'],flush=True)
  proof=offline(plan,mem,pts,B/('offline-'+uuid.uuid4().hex[:8]))
  save(B/'verified.json',proof)
  print(now(),'verified',len(proof['inputs']),flush=True)
  return
 require(mode=='run','validate or run')
 frozen=read(pp)
 plan,mem=build([prior(p['task']) for p in frozen['points']])
 validate(plan)
 require(serial(plan)==serial(frozen),'plan drift')
 points={p['id']:p for p in plan['points']}
 proof=read(B/'verified.json')
 require(proof['plan']==plan['id'] and proof['offline'] and len(proof['observations'])==20,'offline drift')
 for k,p in points.items():
  env.boot(p)
  for a in ARMS:
   ev=read(Path(proof['folder'])/p['task']/a/'check.json')
   require(ev['input']==proof['inputs'][k+'/'+a] and ev['seen']==proof['observations'][k],'observation change')
 gate.initialize(plan);gate.set_inputs(proof['inputs'])
 rt=gate.provider_check()
 save(B/'transport.json',dict(at=now(),proof=rt,plan=plan['id']))
 save(B/'started.json',dict(at=now(),plan=plan['id'],pid=os.getpid(),jobs=300))
 print(now(),'started',plan['id'],flush=True)
 dispatch()
if __name__=='__main__':main(sys.argv[1])
