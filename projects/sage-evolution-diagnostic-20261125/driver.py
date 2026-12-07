import json,sys,time,traceback
from pathlib import Path
import importlib
ROOT=Path(__file__).resolve().parent
sys.path.insert(0,str(ROOT))
arm=sys.argv[1]
c=importlib.import_module('campaign' if arm=='v6' else 'matched_learning')
r=c.runner
r.configure()
save=r.write
try:
 parent=c.policy(arm,c.PLAN['initial'][arm])
 source=Path(json.loads((ROOT/'SOURCE.json').read_text())['source'])
 paths=[]
 for p in sorted((source/'learning'/arm).glob('round-*/train/*')):
  try:
   result=json.loads((p/'result.json').read_text());g=json.loads((p/'grade.json').read_text())
   assert result['split']=='train' and result['graph_id']==parent.identity
   assert g['status']=='graded' and g['cleaned'] and g['wz7_cleanup_verified'] and not g.get('cleanup_errors')
   assert g['project_tokens']==result['project_tokens']
   paths.append(p)
  except Exception: pass
 assert paths,'no valid training'
 paths=paths[:2]
 save(ROOT/'training-inputs.json',[str(p) for p in paths])
 child=c.propose(arm,0,parent,paths)
 save(ROOT/'candidate-roundtrip.json',dict(identity=child.identity,reloaded=c.policy(arm,json.loads(json.dumps(child.to_dict()))).identity,changed=child.identity!=parent.identity))
 if child.identity==parent.identity:
  save(ROOT/'natural-review.json',dict(approved=False,reason='unchanged_candidate'))
  raise ValueError('natural candidate unchanged; directed diagnosis needed')
 tid=c.PLAN['validation'][0]
 rows=[]
 for label,p in [('parent',parent),('candidate',child)]:
  save(ROOT/'diagnostic-status.json',dict(state='validation',arm=arm,label=label,task=tid,at=time.time()))
  rows.append(c.episode(c.make_job(arm,tid,p,'validation','validation/'+label+'/'+tid)))
 review=c.assess(parent,child,[rows[0]],[rows[1]],c.PLAN['train'])
 save(ROOT/'review.json',review)
 selected=child if review['approved'] else parent
 save(ROOT/'frozen-selected.json',selected.to_dict())
 assert c.policy(arm,json.loads((ROOT/'frozen-selected.json').read_text())).identity==selected.identity
 # Deterministic selection fixtures exercise both branches separately from real results.
 a=dict(rows[0],score=0,tokens=100);b=dict(rows[1],score=1,tokens=100)
 yes=c.assess(parent,child,[a],[b],c.PLAN['train'])
 no=c.assess(parent,child,[dict(a,score=1)],[dict(b,score=0)],c.PLAN['train'])
 assert yes['approved'] and not no['approved']
 save(ROOT/'offline-selection-fixtures.json',dict(accept=yes,reject=no,synthetic=True))
 save(ROOT/'diagnostic-status.json',dict(state='finished',arm=arm,review=review,selected=selected.identity,at=time.time()))
except Exception as e:
 save(ROOT/'diagnostic-status.json',dict(state='blocked',arm=arm,error=repr(e),traceback=traceback.format_exc(),at=time.time()))
 raise
