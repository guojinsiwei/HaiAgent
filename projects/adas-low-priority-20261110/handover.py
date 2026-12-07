from pathlib import Path
import json,os,signal,time,subprocess,fcntl,sys
W=Path('/data/share/lizh639/server-experiment-patrol-20261110');D=W/'adas-low-priority-20261110'
BENCH='webarena_verified'
def read(p):return json.loads(p.read_text())
def save(v):
 p=D/'handover.tmp';p.write_text(json.dumps(v,indent=2));p.replace(D/'handover.json')
def proc(pid):
 try:
  p=Path('/proc')/str(pid);s=(p/'stat').read_text().rsplit(')',1)[1].split()
  return {'pid':pid,'start':s[19],'state':s[0],'args':[x.decode() for x in (p/'cmdline').read_bytes().split(b'\0') if x]}
 except (OSError,ValueError):return None
def same(v):
 p=proc(v['pid']);return bool(p and p['start']==v['start'] and p['args']==v['args'] and p['state'] not in ('Z','X'))
with (D/'handover.lock').open('a') as lease:
 try:fcntl.flock(lease,fcntl.LOCK_EX|fcntl.LOCK_NB)
 except BlockingIOError:sys.exit()
 targets=[]
 for p in Path('/proc').glob('[0-9]*/cmdline'):
  try:v=proc(int(p.parent.name))
  except PermissionError:continue
  if v and str(W/'continue_evaluation.py') in v['args'] and BENCH in v['args'] and '--execute' in v['args'] and v['state'] not in ('Z','X'):targets.append(v)
 assert len(targets)==1,'ADAS Web coordinator identity ambiguous'
 old=targets[0];progress=read(W/'continuations'/BENCH/'continuation-progress.json')
 assert progress['status']=='running' and not progress.get('error'),'existing engineering drain; retain boundary'
 children=[proc(a['pid']) for a in progress.get('active',[])];children=[v for v in children if v]
 rec={'at':time.time(),'status':'gracefully_draining_old_dispatcher','old_coordinator':old,'protected_workers':children,'signal_scope':'exact external controller only; workers untouched'}
 save(rec);assert same(old);os.kill(old['pid'],signal.SIGTERM)
 start=time.monotonic()
 while same(old):
  if time.monotonic()-start>7800:
   rec.update(status='bounded_drain_timeout_no_force',at=time.time());save(rec);sys.exit(1)
  rec.update(checked_at=time.time(),remaining_workers=[v['pid'] for v in children if same(v)]);save(rec);time.sleep(3)
 assert not any(same(v) for v in children),'paid workers remain'
 final=read(W/'continuations'/BENCH/'continuation-progress.json')
 if final.get('error') or final['status']!='stopped':
  rec.update(status='retained_engineering_boundary',terminal_status=final['status'],error=final.get('error'),at=time.time());save(rec);sys.exit()
 assert not any((r/n).exists() for r in (W,W.parent/'adas-gui-live-20261109') for n in ('USER-STOP.json','MAINTENANCE-HOLD.json'))
 py='/data/share/lizh639/suz-osworld20-20261023/.venv/bin/python';loader='/data/share/lizh639/cm-live-validation-20261103/run_with_credential.py'
 args=[py,'-B','-u',str(W/'continue_evaluation.py'),'--benchmark',BENCH,'--manifest',str(W/'continuation-authorization.json')]
 q=subprocess.run(args,capture_output=True,text=True,timeout=120)
 if q.returncode!=0:
  rec.update(status='read_only_plan_failed_no_restart',at=time.time());save(rec);sys.exit(1)
 plan=json.loads(q.stdout);assert plan['status']=='planned' and plan['started']==0
 with (D/'resume.log').open('ab') as out:
  child=subprocess.Popen([py,loader]+args+['--execute'],stdin=subprocess.DEVNULL,stdout=out,stderr=subprocess.STDOUT,start_new_session=True)
 rec.update(status='low_priority_controller_requested',new_pid=child.pid,at=time.time());save(rec)
 for _ in range(60):
  p=read(W/'continuations'/BENCH/'continuation-progress.json')
  if p.get('dispatch_priority_policy')=='adas_idle_backfill_until_peer_200_v1':
   rec.update(status='activated',active=p.get('active'),controller_status=p['status'],at=time.time());save(rec);break
  time.sleep(2)
