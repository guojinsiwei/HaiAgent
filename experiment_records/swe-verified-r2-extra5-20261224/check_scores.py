"""Read-only post-grade diagnostic. No API requests. Private test logs stay in verifier."""
import sys,hashlib,json,os,re,shlex
from pathlib import Path as P
from evaluator import official
from roll_seal import ITEMS,require
from wire import read,save,now,sha
base=P.cwd()
plan=read(base/'design.json')
require(plan['id']=='2db8aa76096e670ef9364bcdcfa132de1c82184c70a25e5db2a7d7db93694d57' and base.name==plan['experiment'],'wrong batch')
out=base/'maintenance-2257'/'offline-check'
original=official.docker
stats=[]
# Run only after the official script produced the reward and numerical summary.
# No names, assertions or raw test outputs leave the offline container.
audit=r"""
from pathlib import Path
import json,re
s=Path('/tmp/verifier-run.log').read_text(errors='replace')
patterns=dict(no_tests=r'no tests ran|collected 0 items',collection=r'ERROR collecting |INTERNALERROR>|errors? during collection',
 import_error=r'ModuleNotFoundError|No module named|ImportError:',missing_command=r'command not found|permission denied',
 resource=r'out of memory|Killed +pytest|Segmentation fault|No space left',network=r'could not resolve|failed to fetch|network is unreachable',
 test_failed=r'\b\d+ failed\b|\bFAILED\b|AssertionError|\bFAIL\b',test_passed=r'\b\d+ passed\b|\bPASSED\b',
 test_error=r'(?m)^ERROR [^:]+::|\b\d+ errors?\b',patch_error=r'(?m)^error: (patch failed:|.*patch does not apply|.*already exists in working directory)')
print('AFTER_GRADE '+json.dumps({k:bool(re.search(v,s,re.I)) for k,v in patterns.items()}))
"""
official.SCRIPT+="\n/opt/paired-parser/python/bin/python3 -I -c "+shlex.quote(audit)+" >&2\n"
def diagnostic(args,*xs,**kw):
    p=original(args,*xs,**kw)
    flags=[json.loads(x[len('AFTER_GRADE '):]) for x in p.stderr.decode(errors='ignore').splitlines() if x.startswith('AFTER_GRADE ')]
    stats.append(flags[-1] if flags else {})
    return p
official.docker=diagnostic
def inspect(d,case,src):
    g=read(d/'official.json')
    blob=(d/src).read_bytes()
    require(sha(blob)==g['patch_sha256'] and g['status']=='graded' and g['score']==int(case=='control'),'original')
    task=g['task']
    stats.clear()
    result=official.assess(ITEMS[task],blob.decode(),out/(task+'-'+case))
    record=dict(task=task,case=case,path=str(d.relative_to(base.parent)),at=now(),prior=g['score'],regrade=result.get('score'),
        status=result.get('status'),reason=result.get('reason'),same_tests=result.get('tests')==g['tests'],
        identical_environment=all(g.get(k)==result.get(k) for k in ['commit','image_id','patch_sha256','verifier','public_metadata_lock','wheel_lock']),
        flags=stats[-1] if stats else {})
    save(out/(task+'-'+case+'.json'),record)
    print(task,case,record['prior'],record['regrade'],record['same_tests'],record['identical_environment'],[k for k,v in record['flags'].items() if v],flush=True)
if __name__=='__main__':
    os.umask(0o077)
    out.mkdir(mode=0o700,parents=True,exist_ok=False)
    inspect(base.parent/'fourtemp-20261221/full/linear/pytest-dev__pytest-7205/attempt-01','control','submission.diff')
    for pt in plan['points']:
        zero=[f.parent for f in sorted((base/'runs'/pt['id']).glob('*/delta_v4/attempt-*/official.json'))
              if read(f)['score']==0 and read(f)['patch_sha256']!=pt['patch'] and (f.parent/'workspace.diff').stat().st_size]
        if zero:inspect(zero[0],'original-zero','workspace.diff')
