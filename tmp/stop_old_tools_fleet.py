"""Explicit user-requested restart: quiesce owned old trials, preserve deliveries."""
import argparse,json,os,signal,sys,time
from pathlib import Path
ROOTS={
 'college':'/var/tmp/longcli-dh-tools-execution-repair3-20261008',
 'cube0':'/mnt/lizh639/longcli-dh-tools-fleet-20261008-cube0',
 'cube1':'/mnt/lizh639/longcli-dh-tools-fleet-20261008-cube1'}
def main():
 ap=argparse.ArgumentParser();ap.add_argument('--slot',choices=list(ROOTS),required=True);args=ap.parse_args()
 root=Path(ROOTS[args.slot]);sys.path.insert(0,str(root))
 from common import save
 from fleet_worker import alive,configure
 def owned(pid):
  if not alive(pid):return False
  proc=Path('/proc',str(pid))
  assert proc.stat().st_uid==os.getuid()
  command=(proc/'cmdline').read_bytes()
  assert str(root).encode() in command and b'fleet_worker.py' in command
  return True
 save(root/'fleet-control.json',{'pause_admission':True,'reason':'user_requested_full_restart','time':time.time()})
 launch=json.loads((root/('fleet-'+args.slot+'-launch.json')).read_text())
 controller=launch['pid']
 if owned(controller):os.kill(controller,signal.SIGSTOP)
 runner=configure('college' if args.slot=='college' else 'cube')
 stopped=[];errors=[]
 for directory in (root/'jobs').iterdir():
  if (directory/'summary.json').exists():continue
  hp=directory/'health.json'
  if not hp.exists():continue
  h=json.loads(hp.read_text());pid=h.get('pid')
  # College remote-transfer stubs belong to Cube and are never local kill targets.
  if pid is None:continue
  try:
   if owned(pid):
    os.kill(pid,signal.SIGSTOP)
    descendants=[];front=[pid]
    while front:
     parent=front.pop()
     cp=Path('/proc',str(parent),'task',str(parent),'children')
     children=[int(x) for x in cp.read_text().split()] if cp.exists() else []
     for child in children:
      proc=Path('/proc',str(child))
      if proc.exists():
       assert proc.stat().st_uid in (os.getuid(),65534)
       os.kill(child,signal.SIGSTOP);descendants.append(child);front.append(child)
    for child in reversed(descendants):
     try:os.kill(child,signal.SIGKILL)
     except ProcessLookupError:pass
    os.kill(pid,signal.SIGKILL)
   runner.preserve_task(directory,h)
   h.update(stop_reason='user_requested_full_restart',interrupted_by_user=True,ended=time.time(),updated=time.time())
   save(directory/'summary.json',h);save(hp,h);stopped.append(directory.name)
  except Exception as error:errors.append({'job':directory.name,'error_type':type(error).__name__})
 if owned(controller):os.kill(controller,signal.SIGKILL)
 save(root/('fleet-'+args.slot+'-health.json'),{'state':'retired_by_user','pid':controller,
  'active':[],'pending':[],'errors':errors,'updated':time.time(),'mail_enabled':False})
 receipt={'state':'retired_by_user','stopped':stopped,'errors':errors,'time':time.time(),
  'raw_results_preserved':True,'paid_model_calls':0,'mail_enabled':False}
 save(root/'user-restart-receipt.json',receipt)
 if args.slot=='college':save(root/'health.json',dict(receipt,state='needs_attention',active=[],pending=[],fatal='user_requested_full_restart',updated=time.time()))
 print(json.dumps(receipt));sys.exit(1 if errors else 0)
if __name__=='__main__':main()
