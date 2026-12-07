from pathlib import Path
import json,time
R=Path('/data/share/lizh639/aflow-gui-live-20261110')
def read(p):return json.loads(p.read_text())
out={'at':time.time(),'root':str(R),'benchmarks':{}}
for n in ['DEPLOYMENT.json','source-lock.json','preflight.json','VERIFY-sandbox.json','ORIGINAL-SOURCE-VERIFY.json','driver-start.json','launch.json','completion.json']:
 if (R/n).exists():out[n]=read(R/n)
out['original_tests']=(R/'offline/original-tests.log').read_text()
for b in ['osworld_verified','webarena_verified']:
 run=R/'runs'/b;v={'evaluations':[],'cases':[]}
 for n in ['launch.json','status.json','completion.json']:
  if (run/n).exists():v[n]=read(run/n)
 for p in run.glob('evaluations/*/*/*/progress.json'):
  data=read(p);v['evaluations'].append({'path':str(p.relative_to(R)),**{k:data[k] for k in ['at','active','completed','pending','blocked']},'waiting_dependency':len(data['waiting_dependency'])})
 for p in run.glob('evaluations/*/*/*/repeat-*/*/execution.json'):
  c=p.parent;item={'case':str(c.relative_to(R)),'task_id':c.name,'frames':len(list(c.glob('screenshot-*.png'))),'responses':len((c/'model-responses.jsonl').read_text().splitlines()) if (c/'model-responses.jsonl').exists() else 0}
  for n in ['status.json','result.json','completion.json','sandbox.json','sandbox-cleanup.json']:
   if (c/n).exists():item[n]=read(c/n)
  if (c/'cost-ledger.jsonl').exists():
   rows={}
   for line in (c/'cost-ledger.jsonl').read_text().splitlines():
    x=json.loads(line);rows[x['id']]=x
   item['usage']={'requests':len(rows),'settled':sum(x['status']=='settled' for x in rows.values()),'reserved':sum(x['status']=='reserved' for x in rows.values()),'settled_cost_cny':sum(x['charge_cny'] for x in rows.values() if x['status']=='settled')}
  v['cases'].append(item)
 out['benchmarks'][b]=v
print(json.dumps(out,ensure_ascii=False))
