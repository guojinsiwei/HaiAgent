"""Hide only non-runnable ZH_A tickets, retain inode, lock and original age."""
from pathlib import Path
import sys,json,time,fcntl,os
W=Path('/data/share/lizh639/server-experiment-patrol-20261110');sys.path.insert(0,str(W));import shared_pool as pool
ROOT=W.parent/'zh-no-memory-batch-20261110';OUT=W/'zh-a-frontier-gate-20261110'
def eligible(t,bench):
 raw=t['environment_task']
 if bench=='webarena_verified':return set(raw['sites'])<={'shopping','shopping_admin','reddit','gitlab'}
 return t['task_id']!='69acbb55-d945-4927-a87b-8480e1a5bb7e' and not any('googledrive' in s.get('type','').lower() for s in raw.get('config',[]))
def allowed(tasks,state,created,bench):
 if state.get('blocked') or state.get('state') not in ('running','waiting_capacity','waiting_dependency'):return set()
 phase=state.get('phase');pending=[t for t in tasks if t['split']==('train' if phase=='evolution' else 'heldout') and t['task_id'] not in created and eligible(t,bench)]
 room=max(0,4-len(state.get('pending_learning',[]))-len(state.get('active',[]))) if phase=='evolution' else len(pending)
 return {t['task_id'] for t in pending[:room]}
def main():
 OUT.mkdir(exist_ok=True);lock=(OUT/'guard.lock').open('a');fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
 start=time.time()
 while time.time()-start<86400:
  summary={};owners=0
  for bench in pool.BENCHES:
   root=ROOT/bench;state=pool.read(root/'progress.json');identity=pool.identity(state.get('pid',0));alive=bool(identity and str(ROOT) in ' '.join(identity['args']));owners+=alive
   tasks=pool.read(root/'tasks.json',[]);phase=state.get('phase','evolution');created={p.name for p in (root/'cases'/phase).glob('*')};ready=allowed(tasks,state,created,bench) if alive else set()
   gate=pool.ROOT/bench/'execution';q=gate/'queue';hidden=restored=0
   with (gate/'dispatch.lock').open('a') as guard:
    fcntl.flock(guard,fcntl.LOCK_EX)
    for p in list(q.glob('*')):
     is_hidden=p.name.startswith('.zh-a-frontier-')
     if p.name.startswith('.') and not is_hidden:continue
     try:v=json.loads(p.read_text())
     except (OSError,ValueError):continue
     if not v.get('key','').startswith('zh-batch:'+bench+':'):continue
     if v.get('pid')!=state.get('pid') or not alive:continue
     who=pool.identity(v['pid'])
     if not who or who['start']!=v['start']:continue
     task=v['key'].split(':')[-1];target=q/v['name']
     if task not in ready and not is_hidden:p.rename(q/('.zh-a-frontier-'+v['name']));hidden+=1
     elif task in ready and is_hidden and not target.exists():p.rename(target);restored+=1
   summary[bench]={'ready_frontier':sorted(ready),'hidden_this_pass':hidden,'restored_this_pass':restored,'hidden_total':len(list(q.glob('.zh-a-frontier-*'))),'owner_alive':alive}
  pool.write(OUT/'progress.json',{'at':time.time(),'pid':os.getpid(),'policy':'runnable_frontier_only','summary':summary,'original_ticket_age_preserved':True,'worker_signals':0})
  if not owners:break
  time.sleep(.5)
if __name__=='__main__':main()
