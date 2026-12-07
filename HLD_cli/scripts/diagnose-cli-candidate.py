"""Read-only phase attribution for the finished paired V7 experiment."""
from pathlib import Path
import base64,json,subprocess

code=r'''
from pathlib import Path
from collections import Counter
import json
root=Path('/mnt/sdb/home/lizh639/tb2-hld-v7-cli-paired5-20261202')
health=json.loads((root/'health.json').read_text());output=[]
for row in health['rows']:
 trial=Path(row['result']['trial']);live=trial/'agent/live';events=[];states=[]
 for p in (live/'kz').glob('*.json'):
  try:
   d=json.loads(p.read_text())
   if d.get('full'):states.append(d)
  except (ValueError,OSError):pass
 for p in (live/'kz').glob('*.jsonl'):
  for line in p.read_text(errors='replace').splitlines():
   try:events.append(json.loads(line))
   except ValueError:pass
 events.sort(key=lambda e:(e.get('time',''),e.get('commitSeq',0),e.get('eventIndex',0)))
 counts=Counter(e.get('event') for e in events)
 role_requests=Counter(e.get('role') for e in events if e.get('event')=='role_request')
 native=[];reviews=[];recovery=[];routes=[];milestones=[]
 for e in events:
  event=e.get('event')
  if event=='outcome':
   r=e.get('evidence') or {};native.append({'id':r.get('id'),'time':e.get('time'),'command':str(r.get('command',''))[:450],
    'exitCode':r.get('exitCode'),'complete':r.get('complete'),'stdout':str(r.get('stdout',''))[-900:],'stderr':str(r.get('stderr',''))[-900:]})
  if event in ['cli_critic_review','critic_review','critic_unavailable','completion_review_deferred','completion_recovery_queued','semantic_plan_failed']:
   reviews.append({k:e.get(k) for k in ['time','hostSeq','event','complete','reason','missing_steps','cached','accepted','error','paid_verdict_calls'] if k in e})
  if event in ['completion_recovery_queued','semantic_replan_queued','semantic_route_selected','semantic_plan_accepted']:
   recovery.append({k:e.get(k) for k in ['time','hostSeq','event','reason','trigger','active','route_id'] if k in e})
  if event=='request_admitted':milestones.append({'time':e.get('time'),'role':e.get('role'),'requests':e.get('usage',{}).get('requests')})
 for saved in states:
  full=saved['full'];planner=full.get('semanticPlanner',{})
  routes.extend({k:r.get(k) for k in ['id','hypothesis','mechanism','target','executions','complete_observations','public_checks','status','retired_reason']} for r in planner.get('routes',[]))
 last=max(states,key=lambda d:d.get('commitSeq',0)) if states else {}
 full=last.get('full',{})
 commands=Counter(n['command'] for n in native)
 output.append({'arm':row['arm'],'task':row['task'],'reward':row['result'].get('reward'),'trial':str(trial),
  'event_counts':dict(counts),'auxiliary_role_requests':dict(role_requests),'full_usage':full.get('usage'),
  'first_critic_request':next((m for m in milestones if m['role']=='critic'),None),
  'last_milestones':milestones[-6:],'completion':{k:v for k,v in full.get('completion',{}).items() if k not in ['observationHistory']},
  'reviews':reviews,'recoveries':recovery,'routes':routes,
  'frequent_native_commands':commands.most_common(8),'native_first':native[:6],'native_last':native[-8:]})
print(json.dumps(output))
'''
cmd="python3 -c \"import base64;exec(base64.b64decode('"+base64.b64encode(code.encode()).decode()+"'))\""
r=subprocess.run(['ssh','-T','-o','BatchMode=yes','-o','ConnectTimeout=12','-i','C:/Users/54177/.ssh/cubestudio_notebook','lizh639@172.16.108.236',cmd],capture_output=True,text=True,timeout=120)
if r.returncode:raise RuntimeError(r.stderr[-1200:])
rows=json.loads(r.stdout)
out=Path(__file__).resolve().parents[1]/'verification/v7-cli-paired5-20261202/phase-diagnostics.json'
out.write_text(json.dumps(rows,indent=2),encoding='utf-8')
for row in rows:
 print(json.dumps({k:row[k] for k in ['arm','task','reward','auxiliary_role_requests','full_usage','first_critic_request','last_milestones','frequent_native_commands']}))
 if row['arm']=='hld-new' and row['reward']==0:
  print(json.dumps({k:row[k] for k in ['task','reviews','recoveries','native_first','native_last']}))
