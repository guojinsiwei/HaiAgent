"""Infrastructure admission: prefer fewer graded tasks, with reserved oldest turns."""
from contextlib import contextmanager
import fcntl,json,os,time,uuid
from pathlib import Path

def read(p,default=None):
 try:return json.loads(Path(p).read_text())
 except (OSError,ValueError):return default if default is not None else {}
def write(p,value):
 p=Path(p);p.parent.mkdir(parents=True,exist_ok=True);tmp=p.with_name(p.name+'.'+str(os.getpid())+'.tmp');tmp.write_text(json.dumps(value));tmp.replace(p)
def normalized_root(root):
 root=Path(root)
 for p in [root,*root.parents]:
  if p.name in ['solver-seed','lite-osworld-solver-glm-20261107']:return p
 return root
def group_of(case,arm=None):
 case=Path(case)
 if 'zh-v3' in case.parts:return 'ZH'
 for p in [case,*case.parents]:
  if (p/'execution.json').exists():return read(p/'execution.json').get('config',{}).get('arm',arm or 'unknown')
  if p.name=='arms':break
 return arm or 'unknown'
def valid_rows(rows):
 return {x['task_id'] for x in rows if x.get('official_score') is not None and x.get('status') not in ['engineering_failure','paused','budget_skip']}
def rows(p):
 x=read(p,[]);return x if isinstance(x,list) else x.get('results',[])
def effective_counts(base):
 base=normalized_root(base);stage='expansion-200' if base.name.startswith('lite-osworld') else 'expansion-165'
 counts={}
 for group in ['baseline','exploration','local_memory','exploration_local','task_memory','full','ZH']:
  old=base/'maintenance/zh-v3' if group=='ZH' else base
  arm='full' if group=='ZH' else group
  new=old/'maintenance'/stage;d=(new if (new/'arms'/arm/'train/status.json').exists() else old)/'arms'/arm
  train=read(d/'train/status.json');seen=valid_rows(train.get('results',[]))
  # Historical heldout files in a reconstructed, still-training phase are stale.
  if d.parent.parent==new:
   seen|=valid_rows(rows(old/'arms'/arm/'heldout/results.json'))
   seen|=valid_rows(rows(d/'heldout/results.json'))
  elif train.get('status')=='completed':seen|=valid_rows(rows(d/'heldout/results.json'))
  # Supplementary repairs replace one original failure. A set prevents copied-phase double counting.
  S=base/'maintenance/all-arm-safe-repair-20261108'
  for p in S.glob('runner-*/cases/'+arm+'-*/worker-result.json'):
   r=read(p)
   if group!='ZH':seen|=valid_rows([r]) if r else set()
  counts[group]=len(seen)
 return counts
from zh_dispatch_policy import choose,metadata,select_ticket,granted
def marker_for(case):
 case=Path(case)
 for p in [case,*case.parents]:
  if (p/'worker.json').exists():return p/'admission-wait.json'
 return case/'admission-wait.json'
@contextmanager
def priority_slot(root,case,stop,arm=None,web=False):
 base=normalized_root(root);gate=base/('fair-web-slots' if web else 'episode-slots');queue=gate/'queue';queue.mkdir(parents=True,exist_ok=True)
 name=str(time.monotonic_ns()).zfill(22)+'-'+uuid.uuid4().hex;ticket=queue/name
 hidden=queue/('.'+name);owner=hidden.open('x+');fcntl.flock(owner,fcntl.LOCK_EX)
 group=group_of(case,arm);info={'at':time.time(),'name':name,'pid':os.getpid(),**metadata(case,arm)}
 owner.write(json.dumps(info));owner.flush();hidden.replace(ticket);state=marker_for(case)
 def status(waiting):write(state,{'pid':os.getpid(),'at':time.time(),'waiting':waiting,'model_requests':0,'agent_gui_actions':0,'reason':'ZH solve first; graded-count fairness for remaining groups','group':group})
 status(True);held=None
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
     try:value=read(peer);stamp=peer.stat().st_mtime
     except FileNotFoundError:continue
     # Legacy empty FIFO tickets keep an oldest-turn opportunity during transition.
     live.append({'name':peer.name,'at':value.get('at',stamp),'group':value.get('group','legacy'),'stage':value.get('stage','unknown'),'policy_version':value.get('policy_version')})
    dispatch=read(gate/'fair-dispatch.json');now=time.time();changed=False
    if now-dispatch.get('counts_at',0)>15:
     dispatch.update(counts=effective_counts(base),counts_at=now);changed=True
    selected,mode=select_ticket(live,dispatch.get('counts',{}),dispatch,now)
    if selected==name:
     maximum=read(base/'website-capacity.json').get('max_websites',20) if web else read(base/'infrastructure-admission.json')['max_desktops']
     for index in range(maximum):
      f=(gate/('slot-%d.lock'%index)).open('a')
      try:fcntl.flock(f,fcntl.LOCK_EX|fcntl.LOCK_NB)
      except BlockingIOError:f.close();continue
      held=f;ticket.unlink();granted(dispatch,group,mode,now);changed=True;break
    if changed:write(gate/'fair-dispatch.json',dispatch)
   if held is None:time.sleep(.3)
  status(False)
  yield
 finally:
  if held:held.close()
  ticket.unlink(missing_ok=True);owner.close()
def episode_slot(root,case,stop):
 return priority_slot(root,case,stop,web=False)

