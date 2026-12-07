"""Verify frozen production requests before any model client is constructed."""
import argparse
import importlib.util
import json
from pathlib import Path

p=argparse.ArgumentParser();p.add_argument('--runtime',required=True);p.add_argument('--registry',required=True)
p.add_argument('--suite',required=True);p.add_argument('--node',required=True);p.add_argument('--out',required=True)
a=p.parse_args();runtime=Path(a.runtime).resolve();suite_path=Path(a.suite).resolve()
spec=importlib.util.spec_from_file_location('cm_evaluation',runtime/'yz_source/python/evaluation_runner.py')
module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)
state=json.loads((Path(a.registry)/'experience-store.json').read_bytes());suite=json.loads(suite_path.read_bytes())
versions=[v for v in state['versions'].values() if v['id']==state['active'] or v['parent']==state['active'] and not v['quarantined']]
root=Path(a.out).resolve();root.mkdir(exist_ok=False)
class BeforeModelClient(Exception):pass
def stop_before_meter(_cfg,_out):raise BeforeModelClient('equivalence checked; no client constructed')
results=[]
for index,v in enumerate(versions):
 for case in suite['local_cases']:
  out=root/(str(index)+'-'+case['case_id'])
  request={'schema_version':1,'case':case,'task_level':False,
    'arm':'baseline' if v['id']==state['active'] else 'candidate',
    'version':{k:v[k] for k in ['id','policy_id','experiences']},
    'runtime_sha256':state['runtime_sha256'],'output_dir':str(out),'budget_cny':3,
    'allow_live':True,'node':a.node,'base_dir':str(suite_path.parent)}
  try:module.evaluate(request,meter_factory=stop_before_meter)
  except BeforeModelClient:pass
  else:raise AssertionError('expected stop before client')
  check=json.loads((out/'request-equivalence.json').read_bytes());assert check['matched']
  ctx=json.loads((out/'context.json').read_bytes())
  results.append({'case_id':case['case_id'],'arm':request['arm'],'version_id':v['id'],
      'nonintervention_sha256':check['nonintervention_sha256'],
      'experience_count':len(ctx['payload'].get('collaboration',{}).get('experiences',[])),
      'calls':0,'matched':True})
(root/'summary.json').write_text(json.dumps(results,indent=2)+'\n')
print(json.dumps(results))
