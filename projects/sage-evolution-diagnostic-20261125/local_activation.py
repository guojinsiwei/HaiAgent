from pathlib import Path
import json
r=Path('/data/share/lizh639/sage-evolution-diagnostic-20261125/v6')
for p in (r/'validation'/'candidate').glob('*/events.jsonl'):
 e=[json.loads(l) for l in p.read_text().splitlines()];replies={x['number']:x for x in e if x['event']=='reply'}
 for x in e:
  if x['event']=='request' and x.get('state',{}).get('_local_operation'):
   y=replies.get(x['number'],{});print(dict(role=x['role'],number=x['number'],operation=x['state']['_local_operation'],input_tokens=y.get('input_tokens'),output_tokens=y.get('output_tokens')))
 for x in e:
  if x['event'] in ['goal_revision','local_operation_error']:print(x)
