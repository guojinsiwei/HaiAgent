from pathlib import Path
import subprocess,json
b=Path('/data/share/lizh639/sage-evolution-diagnostic-20261125')
py='/data/share/lizh639/sage-3.0.3-zhb186-20261120/.venv/bin/python'
code='''import sys,json
from pathlib import Path
arm=sys.argv[1]
import importlib
c=importlib.import_module('campaign' if arm=='v6' else 'matched_learning')
c.runner.configure()
p=c.policy(arm,c.PLAN['initial'][arm])
s=Path(json.loads((c.ROOT/'SOURCE.json').read_text())['source'])
paths=[]
for d in sorted((s/'learning'/arm).glob('round-*/train/*')):
 try:
  g=json.loads((d/'grade.json').read_text());r=json.loads((d/'result.json').read_text())
  assert g['status']=='graded' and g['cleaned'] and g['wz7_cleanup_verified'] and not g.get('cleanup_errors')
  assert r['split']=='train' and r['graph_id']==p.identity and g['project_tokens']==r['project_tokens']
  paths.append(d)
 except Exception:pass
assert paths
c.save(c.ROOT/'training-inputs.json',[str(x) for x in paths[:2]])
child=c.propose(arm,0,p,paths[:2])
c.save(c.ROOT/'preproposal.json',dict(identity=child.identity,changed=child.identity!=p.identity))
'''
for arm in ['v5','v6']:
 r=b/arm
 assert not (r/'search').exists()
 (r/'preproposal.py').write_text(code)
 with (r/'preproposal.log').open('x') as log:
  p=subprocess.Popen([py,'-Bu',str(r/'preproposal.py'),arm],cwd=r,stdout=log,stderr=subprocess.STDOUT,start_new_session=True)
 print(arm,p.pid)
