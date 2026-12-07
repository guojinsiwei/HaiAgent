from pathlib import Path
import json,statistics
R=Path(__file__).parent
B=json.loads((R.parent/'zh-mechanism-audit-20261112/analysis.json').read_text(encoding='utf8'))
C=json.loads((R/'HISTORICAL-COMPARISON.json').read_text(encoding='utf8'))
out={}
for line in (R/'historical-results.jsonl').read_text(encoding='utf-8-sig').splitlines():
 d=json.loads(line)
 if 'rows' not in d or d['group'] not in C:continue
 bench='webarena_verified' if 'webarena' in d['group'] else 'osworld_verified'
 old={str(x['result']['task_id']):x['result'] for x in d['rows']}
 new={str(x['task_id']):x for x in B['B/'+bench]['rows']}
 common=C[d['group']]['paired_tasks']
 row={'n':len(common),'different_task_hashes':[k for k in common if old[k].get('task_sha256')!=new[k].get('task_sha256')]}
 for name,m in [('old',old),('B',new)]:
  row[name]={}
  for field in ('actual_cost_cny','effective_seconds','model_requests'):
   values=[m[k][field] for k in common if type(m[k].get(field)) in (int,float)]
   row[name][field]={'n':len(values),'mean':statistics.mean(values) if values else None}
 row['old_only_full_success']=sum(old[k]['official_score']==1 and new[k]['official_score']!=1 for k in common)
 row['B_only_full_success']=sum(old[k]['official_score']!=1 and new[k]['official_score']==1 for k in common)
 out[d['group']]=row
(R/'PAIRED-COST-DETAILS.json').write_text(json.dumps(out,ensure_ascii=False,indent=2),encoding='utf8')
for key,value in out.items():print(key,json.dumps(value))
