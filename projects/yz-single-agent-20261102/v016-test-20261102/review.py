import json
from pathlib import Path
R=Path(__file__).resolve().parent
expected=json.loads((R/'plan.json').read_text())['expected_memory_checks_evaluator_only']
rows=[]
for case,wanted in expected.items():
 p=R/'runs'/case/'frozen-memory/result.json'
 if not p.exists():continue
 v=json.loads(p.read_text());item={'id':case,'gate_status':v['status'],'expected_applicable':wanted}
 if v['status']=='gate_passed':
  checks=v['semantic']['selection']['memory_checks']
  item['checks']=checks
  item['matches_expected']=bool(checks) and all(c['applicable'] is wanted for c in checks)
  item['matches_program_conjunction']=all(c['applicable']==all(row['status']=='met' for row in c['conditions']) for c in checks)
 else:item['matches_expected']=False
 rows.append(item)
(R/'condition-review.json').write_text(json.dumps(rows,indent=2))
print(json.dumps(rows,ensure_ascii=False,indent=2))
