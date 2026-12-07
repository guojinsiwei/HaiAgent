from pathlib import Path
import json,collections,datetime,os,shutil,sys
def read(p):
 try:return json.loads(p.read_text())
 except:return {}
def alive(pid):
 try:
  s=Path('/proc',str(pid),'stat').read_text();return s[s.rfind(')')+2:].split()[0]!='Z'
 except:return False
def brief(d,keys):return {k:d.get(k) for k in keys}
def emit(k,x):print(k,json.dumps(x,ensure_ascii=False),flush=True)
emit('TIME',datetime.datetime.now().astimezone().isoformat())
emit('HOST',os.uname().nodename)
if sys.argv[-1]=='wz':
 b=Path('/data/share/lizh639');work=b/'server-experiment-patrol-20261110';r=b/'zh-b-fullgraph-reset-20261112/B/osworld_verified';p=read(r/'progress.json')
 z=brief(p,['at','pid','state','phase','valid','successes','remaining','blocked','pending_learning','frozen_version','version_id']);z['coordinator_alive']=alive(p.get('pid'));z['updates']=len(p.get('updates',[]));z['publications']=sum(e.get('status')=='published' for u in p.get('updates',[]) for e in u.get('evaluations',[]));z['waiting_dependency']=p.get('waiting_dependency');z['active']=[]
 for a in p.get('active',[]):
  ep=Path(a['case'])/'episode';resp=ep/'model-responses.jsonl';status=read(ep/'status.json');z['active'].append({**a,'alive':alive(a.get('pid')),'responses':sum(1 for _ in resp.open()) if resp.exists() else 0,'status':status,'result':read(ep/'result.json')})
 emit('ZHB',z)
 for m in ['vlaa_gui','agent_s3']:
  rs=[]
  for q in (b/'frozen-baselines-20261109/cases/osworld_verified'/m).glob('*/result.json'):
   ss=[x for x in sorted(q.parent.glob('engineering-recovery/*/result.json')) if read(x).get('status')=='completed' and not read(x).get('error')];rs.append(read(ss[-1] if ss else q))
  valid=[x for x in rs if x.get('status')=='completed' and not x.get('error') and type(x.get('official_score')) in (int,float)]
  emit('BASELINE',{'method':m,'valid':len(valid),'success':sum(x['official_score']==1 for x in valid),'result_records':len(rs),'errors':collections.Counter(str(x.get('error',''))[:150] for x in rs if x not in valid)})
 emit('BASE_DISPATCH',read(work/'baseline-continuation/progress.json'))
 for label,path in [('ADAS',work/'continuations/osworld_verified/continuation-progress.json'),('AFLOW',work/'project-recovery/aflow-os/progress.json')]:
  p=read(path);emit(label,{k:v for k,v in p.items() if k not in ['repair_pending_cases','resolved_cases','pending_cases']})
 for label,root in [('ADAS',b/'adas-gui-live-20261109'),('AFLOW',b/'aflow-gui-live-20261110')]:
  groups=collections.defaultdict(list)
  for q in (root/'runs/osworld_verified/evaluations').glob('*/*/*/repeat-*/*/search-result.json'):
   d=read(q);orig=Path(d.get('official_result',str(q.parent/'result.json')));v=read(orig)
   if v.get('status')=='completed' and not v.get('error') and type(v.get('official_score')) in (int,float):groups[d.get('candidate_id')].append(v)
  emit(label+'_RESULTS',{k:{'valid':len(v),'success':sum(x['official_score']==1 for x in v)} for k,v in groups.items()})
else:
 b=Path('/mnt/data3/surf3/osworld-migration-20261112/home/osworld-v2-batch-20261111');emit('ROOT_FILES',[p.name for p in b.glob('*') if p.is_file()])
 candidates=[b/'local-dispatch-progress.json']+list(b.glob('*/local-dispatch-progress.json'))
 for q in candidates:
  if not q.exists():continue
  p=read(q);emit('DISPATCH_PATH',str(q));emit('DISPATCH',{k:v for k,v in p.items() if k not in ['workers','active_keys']});counts=collections.defaultdict(collections.Counter);workers=[]
  for w in p.get('workers',[]):
   ok=alive(w.get('pid'));counts[w.get('method','unknown')][w.get('stage','unknown')+('_live' if ok else '_exited')]+=1;workers.append({**w,'alive':ok})
  emit('METHODS',counts);emit('WORKERS',workers)
 for q in [b/'ADMISSION-HOLD.json',b/'local-dispatch/ADMISSION-HOLD.json',b/'four-methods-20261112/ADMISSION-HOLD.json']:
  if q.exists():emit('HOLD',{'path':str(q),'value':read(q)})
 for camp in ['four-methods-20261112','adas-resume-1112','formal-campaign-glm-FndKRCtH']:
  for m in ['vlaa_gui','agent_s3','adas','aflow','A','B']:
   root=b/camp/m
   if not root.exists():continue
   rs=[]
   for q in root.glob('cases/*/*/result.json'):
    d=read(q)
    if d:rs.append(d)
   for q in root.glob('runs/*/evaluations/*/*/*/repeat-*/*/search-result.json'):
    d=read(q)
    if d:rs.append(d)
   emit('RESULTS',{'campaign':camp,'method':m,'records':len(rs),'valid':sum(x.get('effective') is True or x.get('status')=='completed' and type(x.get('score')) in (int,float) for x in rs),'success':sum((x.get('effective') is True or x.get('status')=='completed') and x.get('score')==1 for x in rs),'errors':collections.Counter(str(x.get('error',x.get('reason','')))[:140] for x in rs if x.get('effective') is False or x.get('status') not in [None,'completed'])})
process=[]
for p in Path('/proc').glob('[0-9]*'):
 try:
  if p.stat().st_uid!=os.getuid():continue
  raw=(p/'cmdline').read_bytes().replace(b'\0',b' ').decode(errors='replace')
  if raw and any(s in raw for s in ['qemu-system','batch.py','episode.py','local_dispatch','local-dispatch','shared_worker.py']):process.append({'pid':int(p.name),'argv':raw[:700]})
 except:pass
emit('PROCESSES',process)
for path in ([Path('/data/share'),Path('/data/docker')] if sys.argv[-1]=='wz' else [Path('/mnt/data3'),Path('/mnt/data4')]):
 if path.exists():
  d=shutil.disk_usage(path);emit('DISK',{'path':str(path),'free_GiB':round(d.free/2**30,1),'used_pct':round(d.used/d.total*100,1)})
emit('LOAD',os.getloadavg())
