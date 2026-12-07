from pathlib import Path
import json,time
b=Path('/data/share/lizh639/sage-evolution-diagnostic-20261125')
for a in ['v4','v5','v6']:
 r=b/a;p=r/'diagnostic-status.json'
 s=json.loads(p.read_text()) if p.exists() else {'state':'waiting'}
 print(a,s)
 if s['state']=='validation':
  p=r/'validation'/s['label']/s['task']/'events.jsonl'
  if p.exists():
   e=[json.loads(l) for l in p.read_text().splitlines()]
   print('live',dict(requests=sum(x['event']=='request' for x in e),gui=sum(x['event']=='gui_receipt' for x in e),age=round(time.time()-e[-1]['at']),local_operations=sum(x['event']=='local_operation' for x in e),goal_revision=sum(x['event']=='goal_revision' for x in e),last=e[-1]['event']))
