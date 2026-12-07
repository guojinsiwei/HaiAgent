from pathlib import Path
from collections import Counter
import json,gzip,base64,datetime
Z=Path('/data/share/lizh639/zh-fullgraph-paired-20261111')
def rd(p):
    try:return json.loads(p.read_text())
    except (FileNotFoundError,ValueError):return {}
out={'at':datetime.datetime.now().isoformat(),'lanes':{},'sources':{}}
for a in 'AB':
 for b in ['osworld_verified','webarena_verified']:
  l=Z/a/b; lane={'progress':rd(l/'progress.json'),'initial':rd(l/'initial-version.json'),'cases':[],'updates':{},'registry':{}}
  for c in (l/'cases/evolution').iterdir():
   e=c/'episode';r=rd(e/'result.json')
   if not r:continue
   t=rd(e/'trajectory.json')
   lane['cases'].append({'path':str(e),'result':r,'trajectory':t,'grade':rd(e/'official-grade.json'),'run_config':rd(e/'run-config.json'),'non_model_stop':rd(e/'non_model_stop.json')})
  arm=l/'arms/without_memory'
  for u in sorted(arm.glob('update-*')):
   lane['updates'][u.name]={str(p.relative_to(u)):rd(p) for p in u.glob('*.json')}
  reg=arm/'train/registry'
  lane['registry_listing']=[str(p.relative_to(reg)) for p in reg.rglob('*.json')]
  for p in reg.glob('*.json'):lane['registry'][p.name]=rd(p)
  lane['versions']={str(p.relative_to(reg)):rd(p) for p in reg.glob('versions/*.json')}
  out['lanes'][a+'/'+b]=lane
for f in ['additive/graph.py','additive/evolution.py','full_adapter.py','yz_source/src/main-workflow.mjs','yz_source/python/main_workflow_execution.py','yz_source/python/main_workflow_evaluation.py','yz_source/python/agent.py']:
 p=Z/'releases/v4/source'/f
 if p.exists():out['sources'][f]=p.read_text()
print(base64.b64encode(gzip.compress(json.dumps(out,ensure_ascii=False).encode(),compresslevel=3)).decode())
