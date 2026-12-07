"""Read-only remote ledger and task timing collection. No provider calls."""
from pathlib import Path
import json,sqlite3,hashlib,datetime,collections
B=Path('/mnt/sdb/home/lizh639')
names=['tb2-hld-recuris50-20261020','tb2-hld-recuris39-20261021','tb2-hld-recuris39-repair4-20261021','tb2-hld-polyglot-repair5-20261021','appworld-three-arm30-20261018','appworld-hld-recuris70-20261020','swepro-hld-recuris15-20261019','tb4-hld-recuris7-20261019','alfworld-hld-recuris-20261022','tb2-hld-old-new10-20261019','swepro-hld-ab5-20261020','tb2-hld-mechanism-ab10-20261022','tb2-budget-double10-20261022']
out={'checked_utc':datetime.datetime.now(datetime.timezone.utc).isoformat(),'roots':{}}
def read(p):
 try:return json.loads(p.read_text())
 except (OSError,ValueError):return {}
def bound(p):
 times=[];counts=collections.Counter();roles=collections.Counter()
 try:
  for line in p.open():
   try:e=json.loads(line)
   except ValueError:continue
   t=e.get('time')
   if isinstance(t,str):times.append(t)
   counts[e.get('event','?')]+=1
   if e.get('event')=='request':roles[e.get('role','?')]+=1
 except OSError:return None
 return {'first':min(times) if times else None,'last':max(times) if times else None,'events':dict(counts),'roles':dict(roles),'bytes':p.stat().st_size}
for name in names:
 r=B/name;d={'ledgers':[],'jobs':[],'health':read(r/'health.json')};out['roots'][name]=d
 p=r/'spending.sqlite'
 if p.exists():
  db=sqlite3.connect(f'file:{p}?mode=ro',uri=True);db.row_factory=sqlite3.Row
  calls=[dict(x) for x in db.execute('select id,job,arm,reserved,actual,state,created from calls order by created,id')]
  d['ledgers'].append({'path':str(p),'realpath':str(p.resolve()),'inode':p.stat().st_ino,'calls':calls,'calls_sha256':hashlib.sha256(json.dumps(calls,sort_keys=True).encode()).hexdigest()})
  meta=dict(db.execute('select key,value from meta'));profile=json.loads(meta.get('profile','{}'))
  d['pricing']={k:v for k,v in profile.items() if k!='jobs'}
 for job in sorted((r/'jobs').glob('*')):
  if not job.is_dir():continue
  j={'name':job.name,'path':str(job),'summary':read(job/'summary.json'),'user_stop':read(job/'user-stop.json'),'trials':[],'logs':[]};d['jobs'].append(j)
  for p in job.glob('*/result.json'):
   if p.parent.name in ['grade','audit']:continue
   v=read(p)
   if 'trial_name' not in v:continue
   j['trials'].append({'path':str(p),**{k:v.get(k) for k in ['id','task_name','trial_name','started_at','finished_at','environment_setup','agent_setup','agent_execution','verifier','exception_info','verifier_result']}})
  lives=list(job.glob('*/agent/live'))+[p for p in [job/'live',job/'audit'] if p.is_dir()]
  for live in lives:
   x={'live':str(live)}
   for f in ['shared.jsonl','route.jsonl']:
    q=live/f
    if q.exists():x[f]=bound(q)
   for f in ['shared-state.json','agent-exit.json','budget-stop.json','limit-stop.json','wall-limit.json']:
    if (live/f).exists():x[f]=read(live/f)
   j['logs'].append(x)
  j['grade']=read(job/'grade/result.json')
print(json.dumps(out,ensure_ascii=False,separators=(',',':')))
