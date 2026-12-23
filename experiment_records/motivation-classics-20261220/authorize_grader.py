"""Require all six environment controls before releasing the two extra parser adapters."""
from bank import *
import subprocess as sp
p=mkplan()
checks={}
for t in p['sources']:
    rs=[read(f) for f in (ROOT/'evaluator/controls'/t).glob('evaluation-*.json')]
    ok=next(r for r in rs if r['status']=='graded' and r['score']==0 and r['commit']==ITEMS[t]['commit']
             and r['patch_sha256']==sha(b'') and r['tests']['PASS_TO_PASS'][0]>0 and r['tests']['PASS_TO_PASS'][1]==0)
    checks[t]=ok['grade_id']
sp.run([sys.executable,'-B','evaluator/verify_dependency_cache.py'],check=True,timeout=120)
save(ROOT/'offline-verified.json',dict(at=now(),controls=checks,plan=p['id'],cache=sha((ROOT/'evaluator/dependency-cache/versions.json').read_bytes())))
print('confirmed',len(checks))

