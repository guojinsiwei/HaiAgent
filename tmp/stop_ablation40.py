import json,os,signal,sys,time
from pathlib import Path
ROOT=Path('/mnt/sdb/home/lizh639/longcli-dh-tools-ablation40-20261008')
sys.path.insert(0,str(ROOT))
from common import save
from runner import preserve_task
def owned(pid):
 if not isinstance(pid,int) or pid<2:return False
 p=Path('/proc',str(pid))
 try:
  if p.joinpath('stat').read_text().rsplit(')',1)[1].split()[0]=='Z':return False
  assert p.stat().st_uid==os.getuid()
  assert str(ROOT).encode() in p.joinpath('cmdline').read_bytes()
  return True
 except FileNotFoundError:return False
launch=json.loads((ROOT/'launch.json').read_text());pid=launch['pid']
if owned(pid):os.kill(pid,signal.SIGSTOP)
h=json.loads((ROOT/'health.json').read_text());stopped=[];errors=[]
for job in h.get('active',[]):
 d=ROOT/'jobs'/job
 if (d/'summary.json').exists():continue
 s=json.loads((d/'health.json').read_text())
 if owned(s.get('pid')):os.kill(s['pid'],signal.SIGSTOP)
for job in h.get('active',[]):
 d=ROOT/'jobs'/job
 if (d/'summary.json').exists():continue
 s=json.loads((d/'health.json').read_text())
 try:
  if owned(s.get('pid')):os.kill(s['pid'],signal.SIGKILL)
  preserve_task(d,s)
  s.update(stop_reason='user_requested_repair_and_full_restart',interrupted_by_user=True,ended=time.time(),updated=time.time())
  save(d/'summary.json',s);save(d/'health.json',s);stopped.append(job)
 except Exception as e:errors.append({'job':job,'error_type':type(e).__name__})
if owned(pid):os.kill(pid,signal.SIGKILL)
h.update(state='needs_attention',active=[],fatal='user_requested_repair_and_full_restart',updated=time.time())
save(ROOT/'health.json',h)
receipt={'state':'retired_by_user','stopped':stopped,'errors':errors,'old_records_preserved':True,'time':time.time()}
save(ROOT/'user-restart-receipt.json',receipt);print(json.dumps(receipt))
raise SystemExit(1 if errors else 0)
