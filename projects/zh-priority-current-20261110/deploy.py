from pathlib import Path
import ast, hashlib, json, subprocess, time

W = Path('/data/share/lizh639/server-experiment-patrol-20261110')
D = W / 'zh-priority-current-20261110'
D.mkdir(exist_ok=True)
module = '''from pathlib import Path
import json,time
W=Path(__file__).resolve().parent
ROOT=W.parent/'zh-memory-ablation50-20261110'
POLICY='zh_ready_solve_first_v1'
def alive(pid):
 try:return (Path('/proc')/str(pid)/'stat').read_text().rsplit(')',1)[1].split()[0] not in ('Z','X')
 except (OSError,ValueError):return False
def ready(s,now):
 return (s.get('state') in ('boundary','dispatching','running','waiting_shared_startup_capacity')
         and s.get('remaining',0)>0 and now>=s.get('cooldown_until',0)
         and not any(alive(a.get('pid',0)) for a in s.get('active',[])))
def waiting(bench):
 if bench!='osworld_verified':return False
 now=time.time(); lanes=[]
 for name,variant in [('zh-with-memory','with_memory'),('zh-without-memory','without_memory')]:
  if any((p/n).exists() for p in (W,ROOT,ROOT/'arms'/variant)
         for n in ('USER-STOP.json','MAINTENANCE-HOLD.json','ENGINEERING-HOLD.json')):continue
  try:s=json.loads((W/'project-recovery'/name/'progress.json').read_text())
  except (OSError,ValueError):continue
  if now-s.get('at',0)>60 or not alive(s.get('pid',0)):continue
  if ready(s,now):lanes.append(name)
 if lanes:
  d=W/'zh-priority-current-20261110';p=d/('waiting-'+str(__import__('os').getpid())+'.json')
  p.write_text(json.dumps({'at':now,'policy':POLICY,'priority_lanes':lanes,'decision':'defer_new_non_zh_dispatch'}))
 return bool(lanes)
'''
ast.parse(module)
(W/'zh_dispatch_priority.py').write_text(module)
changes = {}
for name,needle,replacement in [
 ('baseline_resume.py',"                        if spare_cold_slots(bench) < 2:","                        if __import__('zh_dispatch_priority').waiting(bench):\n                            waits[bench] = 'zh_ready_solve_first_v1';continue\n                        if spare_cold_slots(bench) < 2:"),
 ('project_recovery.py',"        waiting = 'provider_cooldown' if time.time() < cooldown else room(bench)","        waiting = 'provider_cooldown' if time.time() < cooldown else ('zh_ready_solve_first_v1' if __import__('zh_dispatch_priority').waiting(bench) else room(bench))"),
 ('continue_evaluation.py',"                    if pending and len(active) < 4 and time.monotonic() >= next_start:","                    if pending and len(active) < 4 and time.monotonic() >= next_start and not __import__('zh_dispatch_priority').waiting(ctx.bench):")]:
 p=W/name;old=p.read_text();assert old.count(needle)==1,(name,'unexpected source')
 (D/(name+'.before')).write_text(old)
 new=old.replace(needle,replacement);ast.parse(new);p.write_text(new)
 changes[name]={'before':hashlib.sha256(old.encode()).hexdigest(),'after':hashlib.sha256(new.encode()).hexdigest()}
# Pure scheduling checks: no model, GUI, requests or task starts.
import importlib.util
spec=importlib.util.spec_from_file_location('priority',W/'zh_dispatch_priority.py');m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m)
checks=[]
for state,remaining,cooldown,expected in [('boundary',2,0,True),('waiting_shared_startup_capacity',2,0,True),('learning',2,0,False),('repair_pending',2,0,False),('drained',0,0,False),('boundary',2,99999999999,False)]:
 assert m.ready({'state':state,'remaining':remaining,'cooldown_until':cooldown,'active':[]},time.time())==expected
 checks.append(state)
assert m.waiting('webarena_verified') is False
checks.append('web_unchanged')
current=m.alive;m.alive=lambda pid:True
assert not m.ready({'state':'running','remaining':2,'active':[{'pid':1}]},time.time())
m.alive=current;checks.append('inflight_not_preempted')
rec={'at':time.time(),'policy':m.POLICY,'scope':'both current ZH ablation variants; next OS dispatch only','changes':changes,'offline_checks':checks,'model_calls':0,'GUI_actions':0,'capacity_changed':False,'status':'deployed_pending_controller_handover'}
(D/'DEPLOYMENT.json').write_text(json.dumps(rec,indent=2))
print(json.dumps(rec))
