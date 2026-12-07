from pathlib import Path
import json
b=Path('/data/share/lizh639/sage-evolution-diagnostic-20261125');files={}
for arm in ['v4','v5','v6']:
 r=b/arm
 for p in list(r.glob('*.json'))+list((r/'search').glob('*/round-*/*.json'))+list((r/'validation').glob('*/*/grade.json'))+list((r/'validation').glob('*/*/result.json')):
  if p.name not in ['deployment-pins.json','deployment.json','learning-plan.json','matched-plan.json']:
   files[str(p.relative_to(b))]=json.loads(p.read_text())
 for p in (r/'validation').glob('*/*/events.jsonl'):
  files[str(p.relative_to(b))]=[json.loads(l) for l in p.read_text().splitlines() if json.loads(l)['event'] in ['local_node','local_operation','local_operation_error','goal_revision','policy_node','end']]
formal={}
for n in ['sage-v4-v5-matched93-envfix-20261125','sage-v6-learning93-20261125']:
 r=Path('/data/share/lizh639')/n
 formal[n]=json.loads((r/'status.json').read_text())
files['formal-status-final.json']=formal
print(json.dumps(files,ensure_ascii=False))
