"""Deployment-local drain and supervised resume; pinned campaign files stay intact."""
import hashlib,json,os,signal,subprocess,sys,time,types,fcntl
from pathlib import Path
ROOT=Path(__file__).resolve().parent
CFG=json.loads((ROOT/'training72-config.json').read_text())
def save(name,data):
 p=ROOT/name;t=p.with_name(p.name+'.72tmp');t.write_text(json.dumps(data,indent=2));t.replace(p)
def live(rec):
 p=Path('/proc')/str(rec['pid'])
 try:
  s=(p/'stat').read_text().split()
  return s[2]!='Z' and s[21]==str(rec['start'])
 except FileNotFoundError:return False
def workers():
 result=[]
 for p in Path('/proc').iterdir():
  if not p.name.isdigit():continue
  try:
   args=(p/'cmdline').read_bytes().split(b'\0');s=(p/'stat').read_text().split()
   if s[2]!='Z' and str(ROOT/CFG['entry']).encode() in args and (b'--one' in args or b'--propose' in args):result.append(int(p.name))
  except (FileNotFoundError,PermissionError,ProcessLookupError):pass
 return result
def load():
 source=(ROOT/CFG['entry']).read_text()
 assert hashlib.sha256(source.encode()).hexdigest()==CFG['source_sha256']
 for old,new in [('len(groups[0]) == 93','len(groups[0]) == 72'),('planned=93','planned=72'),("v['valid']!=93","v['valid']!=72")]:
  assert source.count(old)==1,(old,source.count(old));source=source.replace(old,new)
 needle="TASKS = {r['id']: r['task'] for r in PLAN['tasks']}"
 assert source.count(needle)==1
 source=source.replace(needle,"PLAN['train']=PLAN['train'][:72]\nPLAN['rounds']=PLAN['rounds'][:9]\n"+needle)
 mod=types.ModuleType('training72_campaign');mod.__file__=str(ROOT/CFG['entry']);sys.modules[mod.__name__]=mod
 exec(compile(source,mod.__file__,'exec'),mod.__dict__)
 original=mod.load_trial
 mapping=json.loads((ROOT/'training-recovery-map.json').read_text()) if (ROOT/'training-recovery-map.json').exists() else {}
 def mapped(out,arm):return original(mapping.get(out,out),arm)
 mod.load_trial=mapped
 mod.runner.configure();mod.validate_plan()
 assert len(mod.PLAN['rounds'])==9 and all(len(x['train'])==8 for x in mod.PLAN['rounds'])
 save('effective-plan72.json',mod.PLAN)
 return mod
def main():
 if '--run' in sys.argv:
  m=load()
  try:m.main()
  except Exception as exc:
   save('status.json',dict(state='blocked',error=type(exc).__name__,detail=str(exc),at=time.time()));raise
  return
 if '--check' in sys.argv:
  m=load();print(json.dumps(dict(train=len(m.PLAN['train']),rounds=len(m.PLAN['rounds']),validation=len(m.PLAN['validation']),test=len(m.PLAN['test']))));return
 with (ROOT/'training72-control.lock').open('a') as lock:
  fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
  deadline=time.monotonic()+10800
  while workers():
   save('training72-status.json',dict(state='draining',workers=workers(),target=72,at=time.time()))
   if time.monotonic()>deadline:raise RuntimeError('Drain timeout; inspect before resuming')
   time.sleep(5)
  # No paid worker remains; only exact frozen coordinators/helpers are retired.
  for rec in CFG['retire']:
   if live(rec):os.kill(rec['pid'],signal.SIGTERM);os.kill(rec['pid'],signal.SIGCONT)
  for _ in range(40):
   if not any(live(r) for r in CFG['retire']):break
   time.sleep(.25)
  else:raise RuntimeError('Original coordinator did not exit')
  m=load()
  # Existing attempts are checked and retained; missing/failed attempts never replay.
  checked=0;failed={}
  for p in (ROOT/'jobs').glob('*.json'):
   job=json.loads(p.read_text());out=ROOT/job['out']
   if not out.exists():continue
   if (out/'container-intent.json').exists():
    proof=out/'cleanup-verified.json'
    if not proof.exists() or not json.loads(proof.read_text()).get('removed'):raise RuntimeError('Unverified cleanup '+str(out))
   try:m.load_trial(job['out'],job['arm']);checked+=1
   except Exception as exc:failed[job['out']]=str(exc)
  save('training72-resume-audit.json',dict(valid=checked,retained_failures=failed,at=time.time()))
  m.runner.check_stop()
  with (ROOT/'training72-campaign.log').open('a') as log:
   child=subprocess.Popen([sys.executable,'-Bu',__file__,'--run'],stdout=log,stderr=subprocess.STDOUT)
   start=(Path('/proc')/str(child.pid)/'stat').read_text().split()[21]
   save('LAUNCHED-before-training72.json',json.loads((ROOT/'LAUNCHED.json').read_text()))
   save('LAUNCHED.json',dict(pid=os.getpid(),start=(Path('/proc/self/stat').read_text().split()[21]),argv=[sys.executable,__file__],target=72,at=time.time()))
   while child.poll() is None:
    save('training72-status.json',dict(state='running',target=72,pid=os.getpid(),child_pid=child.pid,child_start=start,at=time.time()));time.sleep(10)
   save('training72-status.json',dict(state='exited',target=72,exit_code=child.returncode,at=time.time()))
   if child.returncode:
    prior=json.loads((ROOT/'status.json').read_text());save('status.json',dict(state='coordinator_exited',exit_code=child.returncode,previous_state=prior,at=time.time()))
if __name__=='__main__':
 try:main()
 except Exception as exc:
  save('training72-status.json',dict(state='blocked',error=str(exc),at=time.time()));raise
