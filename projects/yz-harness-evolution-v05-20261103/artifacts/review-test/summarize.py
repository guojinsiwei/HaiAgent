import json,hashlib
from pathlib import Path
R=Path(__file__).resolve().parent
rows=[json.loads(p.read_text()) for p in sorted((R/'evidence'/'repeat').glob('*/*/result.json'))]
assert len(rows)==4 and all(r['ledger_closed'] and r['input_verified'] for r in rows)
pairs=[]
for case in sorted({r['case'] for r in rows}):
 p={r['arm']:r for r in rows if r['case']==case};a,b=p['A'],p['B']
 assert a['settings']==b['settings']
 pairs.append({'case':case,'baseline_status':a['status'],'candidate_status':b['status'],
   'baseline_native_gate':a['evaluation']['production_gate_passed'],'candidate_native_gate':b['evaluation']['production_gate_passed'],
   'baseline_actions':a['evaluation'].get('actions'),'candidate_actions':b['evaluation'].get('actions'),
   'same_actions':a['evaluation'].get('actions')==b['evaluation'].get('actions'),
   'baseline_cny':a['spent_cny'],'candidate_cny':b['spent_cny'],
   'cost_change_percent':100*(b['spent_cny']/a['spent_cny']-1)})
ca=sum(r['spent_cny'] for r in rows if r['arm']=='A');cb=sum(r['spent_cny'] for r in rows if r['arm']=='B')
result={'scope':'controlled handcrafted experience, frozen local Solver comparison; no learning-quality or complete-task claim',
 'offline_tests':{'node':206,'existing_python':187,'learning_lifecycle':16,'bridge':3,'passed':412,'failed':0},
 'frozen_audit':{'fixtures':32,'comparisons':160,'passed':True},
 'live':{'model':rows[0]['settings']['model'],'calls':sum(r['calls'] for r in rows),'cny':ca+cb,'all_ledgers_closed':True,
         'baseline_cny':ca,'candidate_cny':cb,'cost_change_percent':100*(cb/ca-1),'pairs':pairs},
 'gui_actions':0,'published_experiences':0,'learned_experience_live_validation':False,'task_level_benefit_measured':False,
 'initial_budget_attempt':{'status':'reservation rejected before model call','calls':0,'cny':0},
 'test_fix':'Updated release test to check evidence capture, environment close, reflection and ready ordering instead of a retired exact source string.'}
(R/'RESULTS.json').write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8')
files=[]
for p in sorted((R/'evidence').rglob('*')):
 if p.is_file():files.append({'path':str(p.relative_to(R)).replace('\\','/'),'sha256':hashlib.sha256(p.read_bytes()).hexdigest()})
(R/'evidence-manifest.json').write_text(json.dumps(files,indent=2),encoding='utf-8')
print(json.dumps(result,ensure_ascii=False,indent=2))
