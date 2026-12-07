"""Shared four-slot website startup gate with ZH solve priority."""
from contextlib import contextmanager
from pathlib import Path
import fcntl,json,os,time,uuid
from zh_dispatch_policy import metadata,select_ticket,granted

def write(path,value):
 path=Path(path);path.parent.mkdir(parents=True,exist_ok=True);tmp=path.with_name(path.name+'.'+str(os.getpid())+'.tmp');tmp.write_text(json.dumps(value));tmp.replace(path)
def read(path):
 try:return json.loads(Path(path).read_text())
 except (OSError,ValueError):return {}
def marker(case):
 case=Path(case)
 for p in [case,*case.parents]:
  if (p/'worker.json').exists():return p/'admission-wait.json'
 return case/'admission-wait.json'
@contextmanager
def cold_start_slot(root,case,stop):
 from priority_admission import normalized_root,effective_counts
 base=normalized_root(root);gate=base/'website-cold-admission';queue=gate/'queue';queue.mkdir(parents=True,exist_ok=True)
 name=str(time.time_ns()).zfill(22)+'-'+uuid.uuid4().hex;ticket=queue/name;temp=queue/('.'+name)
 info=dict(at=time.time(),name=name,pid=os.getpid(),**metadata(case))
 owner=temp.open('x+');fcntl.flock(owner,fcntl.LOCK_EX);owner.write(json.dumps(info));owner.flush();temp.replace(ticket);held=None
 def status(waiting):
  write(marker(case),{'at':time.time(),'waiting':waiting,'reason':'private website cold-start: ZH solve first','model_requests':0,'agent_gui_actions':0,'pid':os.getpid()})
 status(True)
 try:
  while held is None:
   if stop():raise RuntimeError('user_stop')
   with (gate/'dispatch.lock').open('a') as lock:
    fcntl.flock(lock,fcntl.LOCK_EX);live=[]
    for peer in sorted(p for p in queue.iterdir() if not p.name.startswith('.')):
     if peer!=ticket:
      try:
       with peer.open() as f:
        try:fcntl.flock(f,fcntl.LOCK_EX|fcntl.LOCK_NB)
        except BlockingIOError:pass
        else:peer.unlink(missing_ok=True);continue
      except FileNotFoundError:continue
     try:v=read(peer);at=peer.stat().st_mtime
     except FileNotFoundError:continue
     live.append(dict(name=peer.name,at=v.get('at',at),group=v.get('group','legacy'),stage=v.get('stage','unknown'),policy_version=v.get('policy_version')))
    dispatch=read(gate/'fair-dispatch.json');now=time.time();changed=False
    if now-dispatch.get('counts_at',0)>15:dispatch.update(counts=effective_counts(base),counts_at=now);changed=True
    selected,mode=select_ticket(live,dispatch.get('counts',{}),dispatch,now,legacy='fifo')
    if selected==name:
     maximum=read(gate/'settings.json')['max_starting'];assert isinstance(maximum,int) and 1<=maximum<=6
     for i in range(maximum):
      f=(gate/('cold-%d.lock'%i)).open('a')
      try:fcntl.flock(f,fcntl.LOCK_EX|fcntl.LOCK_NB)
      except BlockingIOError:f.close();continue
      held=f;ticket.unlink();granted(dispatch,info['group'],mode,now);changed=True;break
    if changed:write(gate/'fair-dispatch.json',dispatch)
   if held is None:time.sleep(.2)
  status(False)
  yield
 finally:
  if held is not None:held.close()
  ticket.unlink(missing_ok=True);owner.close()
