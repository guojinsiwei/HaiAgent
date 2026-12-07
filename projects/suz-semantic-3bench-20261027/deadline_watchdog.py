"""Finite experiment process supervision, without model calls or chat wakeups."""
import fcntl,json,pathlib,subprocess,time
D=pathlib.Path(__file__).resolve().parent
PY='/data/share/lizh639/opencua-baseline-516-20261026/osworld-repair2/.venv/bin/python'
def read(p):
 try:return json.loads(p.read_text())
 except (OSError,ValueError):return {}
def alive(pid):
 try:
  p=pathlib.Path('/proc')/str(pid);fields=(p/'stat').read_text().rsplit(')',1)[1].split()
  return fields[0] not in ['Z','X'] and str(D/'dispatch.py').encode() in (p/'cmdline').read_bytes().split(b'\0')
 except OSError:return False
lock=(D/'watchdog.lock').open('a');fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
deadline=time.monotonic()+72*3600;child=None;restarts=0
while time.monotonic()<deadline:
 status=read(D/'status.json')
 if status.get('finished')==600 or (D/'STOP').exists():break
 running=alive(status.get('pid',0)) or (child is not None and child.poll() is None)
 if not running:
  with (D/'dispatch.log').open('a') as log:child=subprocess.Popen([PY,'-u',str(D/'dispatch.py')],cwd=D,stdout=log,stderr=log,start_new_session=True)
  restarts+=1
  with (D/'watchdog-events.jsonl').open('a') as f:f.write(json.dumps(dict(time=time.time(),event='restart_dispatcher',pid=child.pid,model_calls=0))+'\n')
 (D/'watchdog-status.json').write_text(json.dumps(dict(time=time.time(),stage='watching',dispatcher_alive=running,restarts=restarts,model_calls=0,gpt_automation=False)))
 time.sleep(15)
