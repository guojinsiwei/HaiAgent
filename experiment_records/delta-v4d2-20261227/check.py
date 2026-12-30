"""Run at the experiment root on example-host. Read-only, no API or model text."""
import json,collections,hashlib,datetime
from pathlib import Path
def rows(f):
 if f.exists():
  with f.open('rb') as h:
   for l in h:
    if l.endswith(b'\n'):
     yield json.loads(l)
def get(p):return json.loads(p.read_bytes())
def digest(s):return hashlib.sha256(s.encode()).hexdigest()
c=Path('v4d2-controller-20261227')
print('TIME',datetime.datetime.now().astimezone().isoformat(),'OLD_HOLD',(Path('v4d-controller-20261227')/'HOLD').exists(),'NEW_HOLD',(c/'HOLD').exists())
print('SOURCE',get(c/'delta-v4d2-rc1.json')['source'])
for label in ('swe0','swe1','tba'):
 d=Path('v4d2-'+label+'-20261227')
 plan=get(d/'backend-plan.json')
 st=get(d/'state.json')
 print(label,plan['id'],get(d/'started.json')['at'],st['phase'],'live',len(st['running']),'queued',st['waiting'],'graded',st['graded'],'passed',st['passed'],'review',st['review'])
 print('workers',st['workers'],'slots',st['api_slots'],'offline checks',len(get(d/'verified.json')['checks']),'held',(d/'HOLD').exists())
 calls=collections.Counter()
 for p in sorted((d/'runs').glob('*/*/*/attempt-*')):
  if not (p/'job.json').exists():continue
  job=get(p/'job.json')
  if not (p/'audit/device/identity.json').is_file():continue
  ident=get(p/'audit/device/identity.json')
  assert ident['source']==plan['v4'] and ident['config']['branchSeed']==digest(job['referenceJob'])
  ends=[r for r in rows(p/'physical.jsonl') if r.get('event')!='start']
  for v in ends:calls[(v.get('requested'),v.get('returned'),v.get('fingerprint'),v.get('version'),v.get('snapshot'),v.get('route',{}).get('peer'))]+=1
  bad=[(i,z.get('role'),z.get('http'),z.get('error'),sum(y.get('role')==z.get('role') and y.get('done') and not y.get('error') for y in ends[i+1:])) for i,z in enumerate(ends) if z.get('error') or z.get('http')!=200]
  events=[r for f in (p/'audit/device/kz').glob('*.jsonl') for r in rows(f) if r.get('event') in ('semantic_initial_selection','semantic_route_execution','semantic_route_observation','semantic_planner_unavailable')]
  draws=[r for r in events if r['event']=='semantic_initial_selection']
  act=[r for r in events if r['event']=='semantic_route_execution']
  if draws:
   a=draws[0]
   assert a['algorithm']=='v4d2.initial.1' and a['seedHash']==digest('v4d.initial.1/'+ident['config']['branchSeed'])
   assert not act or a['selected']==act[0]['route_id']
  print(job['task'],job['repeat'],len(ends),'replies',len(act),'actions',[(len(r['options']),r['recommended'],r['selected']) for r in draws],bad)
 print(dict(calls))
