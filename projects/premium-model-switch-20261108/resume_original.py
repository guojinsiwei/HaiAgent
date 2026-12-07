import json, pathlib, hashlib, os, shutil, subprocess, sys, time
ROOT=pathlib.Path('/mnt/lizh639/jz-webarena-lite-20261107/solver-seed')
HOST=sys.argv[1]
def read(p):return json.loads(p.read_text())
def write(p,v):p.parent.mkdir(parents=True,exist_ok=True);p.write_text(json.dumps(v,indent=2))
def alive(pid):
 try:return pathlib.Path('/proc/%s/stat'%pid).read_text().split(') ',1)[1].split()[0] not in ('Z','X')
 except FileNotFoundError:return False
helper='''import json,hashlib
from pathlib import Path
def install(root,arm,train,heldout):
 import additive.experiment as ex
 original=ex.reusable_result
 def reuse(manifest,case,task,config,version):
  case=Path(case);saved=case/'episode/result.json'
  if not saved.exists():saved=case/'provisioning-result.json'
  if saved.exists():
   job=json.loads((case/'execution.json').read_text());r=json.loads(saved.read_text())
   assert job['task']==task and job['config']==config,'resume input mismatch'
   assert r['status']!='paused','unreconciled interruption'
   assert job['version']==version or r['status']=='engineering_failure','resume version mismatch'
   return dict(r,runtime_source=job['source_sha256'])
  return original(manifest,case,task,config,version)
 ex.reusable_result=reuse
 def training(*a,**k):
  k['resume']=True;k['replay_manifest']=None
  return train(*a,**k)
 def testing(*a,**k):
  k['replay_manifest']={'schema_version':1,'retained':{}}
  return heldout(*a,**k)
 return training,testing
'''
for root in (ROOT,ROOT/'maintenance/zh'):
 p=root/'USER-STOP.json'
 if p.exists():
  assert read(p).get('reason')=='user requested stop engineering repair and switch away from GLM to premium model'
  archive=root/'maintenance/cancelled-model-switch';archive.mkdir(parents=True,exist_ok=True)
  p.rename(archive/('USER-STOP-'+str(time.time_ns())+'.json'))
 p=root/'model-switch-hold.json'
 if p.exists():p.rename(root/'maintenance/cancelled-model-switch'/('hold-'+str(time.time_ns())+'.json'))
launches=[(ROOT,ROOT/('launch-'+HOST+'.json'),['baseline','exploration_local','task_memory'] if HOST=='cube1' else ['exploration','local_memory','full'])]
if HOST=='cube2':launches.append((ROOT/'maintenance/zh',ROOT/'maintenance/zh/launch.json',['full']))
for root,lp,arms in launches:
 launch=read(lp)
 for arm in arms:
  pid=launch['workers'][arm]
  if alive(pid):print(json.dumps({'arm':arm,'root':str(root),'existing':pid}));continue
  d=root/'arms'/arm
  for split in ('train','heldout'):
   for wp in (d/split).glob('task-*/worker.json'):
    w=read(wp)
    if alive(w['pid']):
     cmd=pathlib.Path('/proc/%s/cmdline'%w['pid']).read_bytes().replace(b'\0',b' ').decode()
     assert str(wp.parent/'execution.json') not in cmd,'episode still alive'
  hold=root/'maintenance/engineering-replay-v1/holds'/(arm+'.json')
  if hold.exists():
   assert not alive(read(hold)['owner']),'migration active'
   hold.rename(hold.with_suffix('.cancelled-model-switch.json'))
  stage=d/'cancelled-model-switch-resume';stage.mkdir(exist_ok=True)
  for split in ('train','heldout'):
   for case in (d/split).glob('task-*'):
    job=read(case/'execution.json');saved=case/'episode/result.json'
    if not saved.exists():saved=case/'provisioning-result.json'
    r=read(saved) if saved.exists() else None
    if r is None or r.get('status')=='paused':
     archive=stage/split/case.name;archive.mkdir(parents=True,exist_ok=True)
     if saved.exists():shutil.copy2(saved,archive/'original-result.json')
     r=dict(task_id=job['task']['task_id'],arm=arm,split=split,status='engineering_failure',official_score=None,actions=None,requests=None,actual_requests=None,cost=None,version_id=job['version']['version_id'],error='interrupted_by_cancelled_model_switch; costs and reservations preserved; no request replay')
     write(saved,r);write(archive/'reconciliation.json',{'result':r,'case':str(case),'no_replay':True})
   status=d/split/('status.json' if split=='train' else 'results.json')
   if status.exists():
    old=read(status);shutil.copy2(status,stage/(split+'-before.json'));rows=old['results'] if split=='train' else old
    for i,row in enumerate(rows,1):
     if row.get('status')=='paused':
      case=d/split/('task-%04d'%i);p=case/'episode/result.json'
      if not p.exists():p=case/'provisioning-result.json'
      rows[i-1]=read(p)
    if split=='train':old['status']='running'
    write(status,old)
  entry=pathlib.Path(launch.get('worker_entry',{}).get(arm,launch.get('active_entry',str(root/'launch-protocol-v3.py'))))
  source=entry.read_text();source=source.replace('resume=args.resume, replay_manifest=read(', 'resume=args.resume, replay_manifest=None if args.resume else read(')
  needle='    tasks=plan[\'tasks\'];evaluator=None'
  assert needle in source
  helperpath=stage/'resume_support.py';helperpath.write_text(helper)
  inject="    sys.path.insert(0,"+repr(str(stage))+ ")\n    from resume_support import install\n    run_training_stream,run_heldout=install(root,args.arm,run_training_stream,run_heldout)\n"
  source=source.replace(needle,inject+needle)
  target=stage/'resume-entry.py';compile(source,str(target),'exec');target.write_text(source)
  env=os.environ.copy();env.update(read(ROOT.parent/'environment.json'))
  settings=read(root/'settings-r2.json') if root!=ROOT else read(root/'maintenance/protocol-v3/settings.json')
  env['PYTHONPATH']=os.pathsep.join(settings['pythonpath'])
  with (stage/'resume.log').open('ab') as log:
   p=subprocess.Popen(['/mnt/lizh639/gui-web-formal-20261101/venv311/bin/python','-u',str(target),'arm','--root',str(root),'--arm',arm,'--resume'],env=env,stdin=subprocess.DEVNULL,stdout=log,stderr=log,start_new_session=True)
  launch['workers'][arm]=p.pid;launch.setdefault('worker_entry',{})[arm]=str(target);write(lp,launch)
  write(stage/'receipt.json',{'pid':p.pid,'previous_pid':pid,'model':'glm-5.3-flash','new_budget':False,'original_entry':str(entry),'at':time.time()})
  print(json.dumps({'root':str(root),'arm':arm,'resumed_pid':p.pid}))
