from pathlib import Path
import json,statistics
R=Path(__file__).parent
B=json.loads((R.parent/'zh-mechanism-audit-20261112/analysis.json').read_text(encoding='utf8'))
def valid(r):return r.get('status')=='completed' and type(r.get('official_score')) in (int,float) and not r.get('error')
out={}
for line in (R/'historical-results.jsonl').read_text(encoding='utf-8-sig').splitlines():
 d=json.loads(line)
 if 'rows' not in d:continue
 rows=[x['result'] for x in d['rows']];good=[x for x in rows if valid(x)];bench='webarena_verified' if 'webarena' in d['group'] else 'osworld_verified'
 old={str(x['task_id']):x for x in good};new={str(x['task_id']):x for x in B['B/'+bench]['rows'] if valid(x)};common=sorted(old.keys()&new.keys())
 st={'total':len(rows),'valid':len(good),'success':sum(x['official_score']==1 for x in good),'nonvalid':len(rows)-len(good),'paired_tasks':common,'paired_n':len(common)}
 for name,m in [('old_without_critic',old),('B_with_critic',new)]:
  st[name]={'success':sum(m[k]['official_score']==1 for k in common),'mean_score':statistics.mean(m[k]['official_score'] for k in common) if common else None,'mean_requests':statistics.mean(m[k].get('model_requests',0) for k in common) if common else None,'mean_cost':statistics.mean(m[k].get('actual_cost_cny',0) for k in common) if common else None}
 st['discordant']=[{'task':k,'old_score':old[k]['official_score'],'B_score':new[k]['official_score']} for k in common if (old[k]['official_score']==1)!=(new[k]['official_score']==1)]
 out[d['group']]=st;print(d['group'],json.dumps({k:v for k,v in st.items() if k not in ['paired_tasks','discordant']},ensure_ascii=False))
(R/'HISTORICAL-COMPARISON.json').write_text(json.dumps(out,ensure_ascii=False,indent=2),encoding='utf8')
