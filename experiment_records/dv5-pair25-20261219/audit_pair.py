"""Read-only launch and mechanism counts for this pair. Run from the remote batch directory via stdin."""
from pathlib import Path
import json,collections
from report import report, logs, get
result=report()
counts=collections.Counter()
events=collections.Counter()
contrast=collections.Counter()
detail={}
shapes={}
for r in result['rows']:
 if not r['settled']:continue
 base=Path('live/runs')/r['job']/'parent/audit'
 solver={x['lease'] for x in logs(base/'provider-events.jsonl') if x['event']=='request' and x['role']=='solver'}
 calls=collections.Counter(x['tool_count'] for x in logs(base/'route.jsonl') if x['event']=='request_shape' and x['lease'] in solver)
 seen=logs(base/'dsh.jsonl')
 before=next((i for i,x in enumerate(seen) if x.get('type')=='tool_call'),len(seen))
 shapes[r['job']]={'advertised_tools':dict(calls),'text_before_first_tool':sum(1 for x in seen[:before] if x.get('type')=='text'),'has_tool_call':before<len(seen)}
result['solver_shapes']=shapes
for r in result['rows']:
 if r['arm']!='delta_v5' or r['state']=='waiting':continue
 k=Path('live/runs')/r['job']/'parent/audit/kz'
 for f in k.glob('*.json'):
  s=get(f).get('full',{})
  it=s.get('subgoals',{}).get('items',{})
  detail[r['job']]={'n':len(it),'checked':sum(x.get('checks',0)>0 for x in it.values()),'registered':sum(bool(x.get('definition',{}).get('verification')) for x in it.values()),'status':dict(collections.Counter(x.get('status') for x in it.values()))}
  counts.update(x.get('status') for x in it.values())
 for f in k.glob('*.jsonl'):
  for x in logs(f):
   kind=x.get('event','')
   if 'goal' in kind or kind.startswith(('critic','semantic_plan')):events[kind]+=1
   if kind=='critic_contrast':
    contrast['reviews']+=1
    contrast['probes']+=len(x.get('probes',[]))
    if x.get('required'):contrast['required']+=1
    if x.get('required') and not x.get('ok'):contrast['blocked']+=1
    for p in x.get('probes',[]):contrast[p['status']]+=1
result['mechanism']={'events':dict(events),'goals':dict(counts),'details':detail,'contrast':dict(contrast)}
print(json.dumps(result))
