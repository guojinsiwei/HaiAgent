from pathlib import Path
import json,collections
R=Path(__file__).resolve().parent/'kam-mechanism-audit-20261029-141926'
detail={'stages':{},'loops':[],'bindings':[],'reviews':[],'ineffective':[],'route_actions':{},'planner_errors':[],'semantic':{}}
stages=collections.Counter();latest=collections.Counter();recoveries=collections.Counter();semantic=collections.Counter()
for path in R.glob('*/*/controller.json'):
 c=json.loads(path.read_text());task=path.parent.name;b=path.parent.parent.name
 sem=c.get('semanticTrace',{});semantic['records']+=len(sem.get('records',[]));semantic['segments']+=len(sem.get('segments',[]));semantic['tasks_with_segments']+=bool(sem.get('segments'))
 for e in c.get('events',[]):
  kind=e.get('type')
  if kind=='loop_candidate':detail['loops'].append(dict(task=task,benchmark=b,**e))
 for m in c.get('memoryEffects',[]):detail['bindings'].append(dict(task=task,benchmark=b,**m))
 for m in c.get('memoryOutcomes',[]):
  if isinstance(m.get('semantic_result'),dict):detail['reviews'].append(dict(task=task,benchmark=b,**m))
 for r in c.get('recoveryItems',[]):recoveries[r.get('status')]+=1
 for f in c.get('feedback',[]):
  if f.get('role')=='monitor':
   a=f.get('latest_action',{});latest[a.get('outcome','missing')]+=1
   if a.get('outcome')=='ineffective':detail['ineffective'].append(dict(task=task,benchmark=b,step=f.get('step'),verdict=f['verdict'],latest_action=a))
 if c.get('planner',{}).get('switches'):
  detail['route_actions'][task]=[dict(id=eid,route=e.get('semanticRoute'),action=e.get('action'),receipt=e.get('receipt')) for eid,e in c.get('evidence',{}).items() if eid.startswith('E')]
 agent=path.with_name('agent.jsonl')
 if agent.exists():
  for line in agent.read_text().splitlines():
   try:e=json.loads(line)
   except ValueError:continue
   if e.get('event')=='role_output':stages[(e.get('role'),e.get('stage'))]+=1
   if e.get('event')=='role_protocol_rejected' and e.get('role')=='planner':detail['planner_errors'].append(dict(task=task,benchmark=b,**e))
detail['stages']={str(k):v for k,v in stages.items()};detail['latest_action_outcomes']=dict(latest);detail['recovery_status']=dict(recoveries);detail['semantic']=dict(semantic)
(R.parent/'detail.json').write_text(json.dumps(detail,ensure_ascii=False,indent=2),encoding='utf-8')
print(json.dumps({k:v for k,v in detail.items() if k not in ['route_actions','planner_errors','bindings']},ensure_ascii=False,indent=2))
