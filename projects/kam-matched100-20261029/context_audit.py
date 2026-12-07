from pathlib import Path
import collections,json,statistics,time
N=Path('/data/share/lizh639/kam-matched100-20261029');rows=[];stops=[];errors=[];growth=[];configs={}
for b in ['osworld','webarena_verified']:
 cfg=json.loads((N/'environments'/b/'model-config.json').read_text())
 configs[b]={k:cfg.get(k) for k in ['max_input_tokens','max_output_tokens','initial_output_tokens','role_max_tokens','history_type']}
 for d in (N/'environments'/b/'runs/suz').glob('*'):
  ledger=d/'cost-ledger.jsonl';calls=[]
  if ledger.exists():
   for line in ledger.read_text().splitlines():
    try:e=json.loads(line)
    except ValueError:continue
    if e.get('status')=='settled' and e.get('usage'):
     u=e['usage'];r=dict(benchmark=b,task=d.name,id=e['id'],role=e['role'],input=u['prompt_tokens'],output=u['completion_tokens'],reasoning=u.get('completion_tokens_details',{}).get('reasoning_tokens'),cost=e['charge_cny']);rows.append(r);calls.append(r)
  solver=[r for r in calls if r['role']=='solver']
  if solver:growth.append(dict(benchmark=b,task=d.name,requests=len(solver),first_input=solver[0]['input'],last_input=solver[-1]['input'],max_input=max(r['input'] for r in solver)))
  p=d/'result.json'
  if p.exists():
   result=json.loads(p.read_text());stops.append(dict(benchmark=b,task=d.name,status=result.get('agent_status'),score=result.get('official_score')))
  for name in ['api-errors.jsonl','provider-errors.jsonl','transport-errors.jsonl','agent.jsonl']:
   p=d/name
   if not p.exists():continue
   for line in p.read_text().splitlines():
    low=line.lower()
    if any(k in low for k in ['context_length_exceeded','maximum context length','context window exceeded','too many tokens','input token limit']):errors.append(dict(benchmark=b,task=d.name,file=name,excerpt=line[:500]))
def stats(v):
 s=sorted(v);return dict(n=len(s),median=statistics.median(s),p95=s[min(len(s)-1,int(.95*len(s)))],maximum=max(s),average=sum(s)/len(s)) if s else {}
summary={role:dict(input=stats([r['input'] for r in rows if r['role']==role]),output=stats([r['output'] for r in rows if r['role']==role])) for role in sorted({r['role'] for r in rows})}
out=dict(time=time.time(),configs=configs,calls=len(rows),role_stats=summary,max_input_calls=sorted(rows,key=lambda r:r['input'],reverse=True)[:8],longest_solver_histories=sorted(growth,key=lambda r:r['requests'],reverse=True)[:8],stops=stops,context_errors=errors)
(N/'context-audit.json').write_text(json.dumps(out,indent=2));print(json.dumps(out))
