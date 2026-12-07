from pathlib import Path
import json,time,collections
R=Path('/data/share/lizh639/adas-gui-live-20261109')
def read(p):return json.loads(p.read_text())
out={'at':time.time(),'remote_root':str(R),'deployment':read(R/'DEPLOYMENT.json'),'source_lock':read(R/'source-lock.json'),'preflight':read(R/'preflight.json'),'sandbox_verification':read(R/'VERIFY-sandbox.json'),
 'original_tests_log':(R/'offline/original-tests.log').read_text(),'original_source_verification':read(R/'ORIGINAL-SOURCE-VERIFY.json'),'benchmarks':{}}
for b in ['osworld_verified','webarena_verified']:
 run=R/'runs'/b;v={'cases':[],'evaluations':[]}
 for name in ['launch.json','status.json','completion.json']:
  if (run/name).exists():v[name]=read(run/name)
 p=run/'search/search_state.json'
 if p.exists():
  s=read(p);v['search']={'next_generation':s['next_generation'],'pending':s['pending'],'candidates':[{'id':c['candidate_id'],'status':c['status'],'fitness':c.get('fitness')} for c in s['candidates']]}
 for p in (run/'evaluations').glob('*/*/*/progress.json'):
  x=read(p);v['evaluations'].append({'path':str(p.relative_to(R)),**{k:x[k] for k in ['at','active','completed','pending','blocked']},'waiting_dependency':len(x['waiting_dependency'])})
 for p in (run/'evaluations').glob('*/*/*/repeat-*/*/execution.json'):
  case=p.parent;s={'path':str(case.relative_to(R)),'job':read(p),'frames':len(list(case.glob('screenshot-*.png'))),'responses':len((case/'model-responses.jsonl').read_text().splitlines()) if (case/'model-responses.jsonl').exists() else 0}
  for name in ['result.json','search-result.json','sandbox.json','sandbox-cleanup.json']:
   if (case/name).exists():s[name]=read(case/name)
  if (case/'cost-ledger.jsonl').exists():
   calls={}
   for line in (case/'cost-ledger.jsonl').read_text().splitlines():
    x=json.loads(line);calls[x['id']]=x
   s['usage']={'requests':len(calls),'settled':sum(x['status']=='settled' for x in calls.values()),'accounted_cny':sum(x['charge_cny'] for x in calls.values())}
  v['cases'].append(s)
 out['benchmarks'][b]=v
print(json.dumps(out,ensure_ascii=False))
