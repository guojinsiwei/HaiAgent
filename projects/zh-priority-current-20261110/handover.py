from pathlib import Path
import fcntl,json,os,signal,subprocess,time,sys
W=Path('/data/share/lizh639/server-experiment-patrol-20261110')
D=W/'zh-priority-current-20261110'
def read(p):return json.loads(p.read_text())
def save(v):
 p=D/'aflow-handover.tmp';p.write_text(json.dumps(v,indent=2));p.replace(D/'aflow-handover.json')
def proc(pid):
 try:
  p=Path('/proc')/str(pid);s=(p/'stat').read_text().rsplit(')',1)[1].split()
  return {'pid':pid,'start':s[19],'state':s[0],'args':[x.decode() for x in (p/'cmdline').read_bytes().split(b'\0') if x]}
 except (OSError,ValueError):return None
def same(v):
 p=proc(v['pid']);return p if p and p['start']==v['start'] and p['args']==v['args'] and p['state']!='Z' else None
with (D/'aflow-handover.lock').open('a') as lock:
 try:fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
 except BlockingIOError:sys.exit()
 p=W/'project-recovery/aflow-os/progress.json';s=read(p);old=proc(s['pid'])
 assert old and old['args'][-3:]==[str(W/'project_recovery.py'),'--run','aflow-os']
 assert len(s.get('active',[]))==1
 child=proc(s['active'][0]['pid']);assert child and '--job' in child['args']
 case=Path(s['active'][0]['case']);assert str(case/'execution.json') in child['args']
 rec={'at':time.time(),'status':'preparing','coordinator':old,'protected_worker':child}
 paused=False;retired=False
 try:
  os.kill(old['pid'],signal.SIGSTOP);paused=True
  rec['status']='draining_existing_paid_worker';save(rec);start=time.monotonic()
  while same(child):
   assert same(old),'controller changed'
   assert time.monotonic()-start<7800,'bounded drain exceeded'
   assert not any((r/n).exists() for r in (W,W.parent/'aflow-gui-live-20261110') for n in ('USER-STOP.json','MAINTENANCE-HOLD.json'))
   rec['checked_at']=time.time();save(rec);time.sleep(3)
  assert (case/'result.json').exists() and (case/'search-result.json').exists(),'missing terminal evidence'
  result=read(case/'result.json');err=str(result.get('error') or '').lower()
  if any(t in err for t in ('transport','reserved','network')):
   state=read(p);state['cooldown_until']=max(state.get('cooldown_until',0),time.time()+1200)
   tmp=p.with_suffix('.priority.tmp');tmp.write_text(json.dumps(state));tmp.replace(p)
  assert same(old)
  os.kill(old['pid'],signal.SIGTERM);os.kill(old['pid'],signal.SIGCONT);retired=True
  for _ in range(100):
   if not same(old):break
   time.sleep(.1)
  assert not same(old),'old controller remains'
  py='/data/share/lizh639/suz-osworld20-20261023/.venv/bin/python'
  loader='/data/share/lizh639/cm-live-validation-20261103/run_with_credential.py'
  with (D/'aflow-resume.log').open('ab') as log:
   new=subprocess.Popen([py,loader,py,'-B','-u',str(W/'project_recovery.py'),'--run','aflow-os'],stdin=subprocess.DEVNULL,stdout=log,stderr=subprocess.STDOUT,start_new_session=True)
  rec.update(status='new_priority_controller_requested',new_pid=new.pid,at=time.time());save(rec)
 except BaseException as e:
  if paused and not retired and same(old):os.kill(old['pid'],signal.SIGCONT)
  rec.update(status='handover_failed',error=str(e),at=time.time());save(rec);raise
