"""ADAS dispatch policy only; never creates cases or changes experiment results."""
from pathlib import Path
import json,math,time,fcntl,os
W=Path(__file__).resolve().parent
B=W.parent
D=W/'adas-low-priority-20261110'
POLICY='adas_idle_backfill_until_peer_200_v1'
PEERS=('vlaa_gui','agent_s3','aflow')
_cache={}
def read(p):
 return json.loads(p.read_text())
def process(pid):
 try:return (Path('/proc')/str(pid)/'stat').read_text().rsplit(')',1)[1].split()[0]
 except (OSError,ValueError):return None
def valid(v):
 score=v.get('official_score')
 return v.get('status')=='completed' and type(score) in (int,float) and math.isfinite(score) and 0<=score<=1
def counts(bench):
 now=time.monotonic();cached=_cache.get(bench)
 if cached and now-cached[0]<15:return cached[1]
 result={}
 for method in ('vlaa_gui','agent_s3'):
  base=B/'frozen-baselines-20261109/cases'/bench/method
  keys=set()
  for p in base.glob('*/result.json'):
   v=read(p)
   if valid(v):keys.add(p.parent.name)
  result[method]=len(keys)
 base=B/'aflow-gui-live-20261110/runs'/bench/'evaluations';keys=set()
 for p in base.glob('**/result.json'):
  v=read(p)
  if valid(v):
   rel=p.parent.relative_to(base).parts
   # Candidate/code/split/repeat/task identifies one evaluation; recovery is an overlay.
   if len(rel)>=5 and rel[3].startswith('repeat-'):keys.add(rel[:5])
 result['aflow']=len(keys)
 _cache[bench]=(now,result)
 return result
def peer_waiting(bench):
 s=read(W/'baseline-continuation/progress.json')
 if process(s.get('pid',0)) not in (None,'Z','X','T','t'):
  for method in ('vlaa_gui','agent_s3'):
   g=s.get('groups',{}).get(bench+'/'+method,{})
   actual=sum(a.get('bench')==bench and a.get('method')==method and process(a.get('pid',0)) not in (None,'Z','X') for a in s.get('active',[]))
   if g.get('pending',0)>0 and actual<2 and time.time()>=s.get('cooldown_until',{}).get(bench,0):return True
 lane='aflow-os' if bench=='osworld_verified' else 'aflow-web'
 s=read(W/'project-recovery'/lane/'progress.json')
 return (process(s.get('pid',0)) not in (None,'Z','X','T','t')
         and s.get('state') in ('boundary','dispatching','running','waiting_shared_startup_capacity')
         and not any(process(a.get('pid',0)) not in (None,'Z','X') for a in s.get('active',[]))
         and time.time()>=s.get('cooldown_until',0))
def free_cold(bench):
 d=B/'frozen-baselines-20261109/control'/('os-cold' if bench=='osworld_verified' else 'web-cold')
 free=0
 for i in range(4):
  with (d/(str(i)+'.lock')).open('r') as f:
   try:fcntl.flock(f,fcntl.LOCK_SH|fcntl.LOCK_NB)
   except BlockingIOError:continue
   free+=1
 return free
def decision(progress,active,waiting,free):
 if all(progress.get(p,0)>=200 for p in PEERS):return active>=4,'peer_200_equal_priority',4
 if active>=1:return True,'low_priority_backfill_limit',1
 if waiting:return True,'yield_to_catching_up_peers',1
 if free<4:return True,'yield_cold_start_to_peers',1
 return False,'idle_backfill_only',1
def defer(bench,active):
 try:
  progress=counts(bench);waiting=peer_waiting(bench);free=free_cold(bench)
  blocked,reason,limit=decision(progress,active,waiting,free)
  value={'at':time.time(),'pid':os.getpid(),'policy':POLICY,'benchmark':bench,'effective_evaluation_counts':progress,
         'threshold':200,'repeat_evaluations_counted':True,'engineering_failures_counted':False,
         'ADAS_active':active,'dispatch_limit':limit,'peer_waiting':waiting,'free_cold':free,'defer':blocked,'reason':reason,
         'ZH_priority':'retained separately; 50-task ablation not required to reach 200'}
 except (OSError,ValueError,KeyError,TypeError) as e:
  blocked=True;value={'at':time.time(),'policy':POLICY,'benchmark':bench,'defer':True,'reason':'priority_evidence_unavailable','error_type':type(e).__name__}
 D.mkdir(exist_ok=True);p=D/(bench+'.tmp');p.write_text(json.dumps(value,indent=2));p.replace(D/(bench+'.json'))
 return blocked
