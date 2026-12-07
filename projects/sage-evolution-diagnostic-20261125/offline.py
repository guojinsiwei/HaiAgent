from pathlib import Path
import subprocess
b=Path('/data/share/lizh639/sage-evolution-diagnostic-20261125');py='/data/share/lizh639/sage-3.0.3-zhb186-20261120/.venv/bin/python'
code='''import sys,json,copy
from pathlib import Path
import importlib
arm=sys.argv[1];c=importlib.import_module('campaign' if arm=='v6' else 'matched_learning')
p=c.policy(arm,c.PLAN['initial'][arm]);v=json.loads((c.ROOT/'search'/arm/'round-00'/'proposal.json').read_text());q=c.policy(arm,v['graph' if arm=='v4' else 'workflow'])
assert c.policy(arm,json.loads(json.dumps(q.to_dict()))).identity==q.identity
base=dict(task_id=c.PLAN['validation'][0],split='validation',comparison_key='offline-fixture',tokens=100)
a=dict(base,policy_id=p.identity,score=0);b=dict(base,policy_id=q.identity,score=1)
y=c.assess(p,q,[a],[b],c.PLAN['train']);n=c.assess(p,q,[dict(a,score=1)],[dict(b,score=0)],c.PLAN['train']);assert y['approved'] and not n['approved']
checks={}
for label,value in [('unknown_field',{**q.to_dict(),'unauthorized':True})]:
 try:c.policy(arm,value)
 except Exception:checks[label]='rejected'
 else:checks[label]='accepted'
if arm=='v6':
 w=copy.deepcopy(q.to_dict());w['procedures']['converter'][0]['op']='revise_goals'
 try:c.policy(arm,w)
 except ValueError:checks['converter_goal_revision']='rejected'
 else:raise AssertionError('role permission bypass')
c.save(c.ROOT/'offline-checks.json',dict(synthetic=True,accept=y,reject=n,permission=checks,roundtrip_identity=q.identity))
print(arm,'offline checks passed',checks)
'''
for arm in ['v4','v5','v6']:
 r=b/arm;(r/'offline_checks.py').write_text(code)
 p=subprocess.run([py,str(r/'offline_checks.py'),arm],cwd=r,capture_output=True,text=True)
 print(p.stdout,p.stderr[-1500:])
