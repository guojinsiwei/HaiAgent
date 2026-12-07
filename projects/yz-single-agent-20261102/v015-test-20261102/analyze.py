import json,statistics,time
from pathlib import Path
R=Path(__file__).resolve().parent
rows=[]
for p in (R/'runs').glob('*/*/result.json'):
 v=json.loads(p.read_text());v['seconds']=v['finished']-v['started']
 usages=[json.loads(line).get('usage',{}) for line in (p.parent/'model-responses.jsonl').read_text().splitlines()] if (p.parent/'model-responses.jsonl').exists() else []
 v['prompt_tokens']=sum(u.get('prompt_tokens',0) for u in usages)
 v['output_tokens']=sum(u.get('completion_tokens',0) for u in usages)
 v['reasoning_tokens']=sum(u.get('completion_tokens_details',{}).get('reasoning_tokens',0) for u in usages)
 requests=[json.loads(line) for line in (p.parent/'model-requests.jsonl').read_text().splitlines()]
 settings=[{k:q['payload'].get(k) for k in ('model','max_tokens','reasoning_effort','temperature')} for q in requests if 'payload' in q]
 assert all(s=={'model':'glm-5.3-flash','max_tokens':16384,'reasoning_effort':None,'temperature':0} for s in settings),settings
 v['model_settings_verified']=True
 if v['status']=='gate_passed':
  semantic=v['semantic'];v['premature_termination']=v['actions'] in (['DONE'],['FAIL'])
  v['experience_count']=len(semantic['experiences']);v['memory_checks_count']=len(semantic['selection']['memory_checks'])
  saved=json.loads((p.parent/'exploration.json').read_text())
  v['provenance_count']=sum(len(s) for s in saved.get('provenance',{}).values())
 rows.append(v)
groups=[]
for mode in ('primary','memory','repeat-1','repeat-2'):
 chosen=[v for v in rows if v['mode']==mode]
 groups.append({'mode':mode,'completed':len(chosen),'passed':sum(v['status']=='gate_passed' for v in chosen),'calls':sum(v['calls'] for v in chosen)})
report={'time':time.time(),'version':'single-semantic-0.1.5','groups':groups,'rows':rows,'actual_calls':sum(v['calls'] for v in rows),'spent_cny':sum(v['spent_cny'] for v in rows),'ledger_closed':all(v['ledger_closed'] for v in rows),'gui_actions':sum(v['gui_actions'] for v in rows),'median_seconds':statistics.median(v['seconds'] for v in rows) if rows else None,'min_seconds':min((v['seconds'] for v in rows),default=None),'max_seconds':max((v['seconds'] for v in rows),default=None),'new_episode_success_rate':None}
(R/'analysis.json').write_text(json.dumps(report,indent=2))
print(json.dumps({k:v for k,v in report.items() if k!='rows'},indent=2))
