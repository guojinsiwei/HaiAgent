"""Isolated post-grade repair for one SWE-Verified point. No API requests. Private test logs stay in verifier."""
import sys,hashlib,json,os,re,shlex
from pathlib import Path as P
from evaluator import official
from roll_seal import ITEMS,require
from wire import read,save,now,sha
base=P.cwd()
plan=read(base/'design.json')
require(plan['id']=='2db8aa76096e670ef9364bcdcfa132de1c82184c70a25e5db2a7d7db93694d57' and base.name==plan['experiment'],'wrong batch')
out=base/'maintenance-2257'/'regrade-4661'
original=official.docker
stats=[]
# Run only after the official script produced the reward and numerical summary.
# No names, assertions or raw test outputs leave the offline container.
audit=r"""
from pathlib import Path
import json,re
s=Path('/tmp/verifier-run.log').read_text(errors='replace')
patterns=dict(collect=r'(?m)^(?:_+ *)?ERROR collecting |^\s*!+.*errors? during collection', no_cases=r'(?m)^(?:=+ +)?no tests ran in|^collected 0 items',
 missing_module=r'(?m)^(?:E\s+)?ModuleNotFoundError:', missing_symbol=r'(?m)^(?:E\s+)?ImportError: cannot import name',
 project_symbol=r'''(?m)^(?:E\s+)?ImportError: cannot import name .{1,100} from ['"](?:pylint|sympy|pytest|_pytest)[.'"]''',
 external_module=r'''(?m)^(?:E\s+)?ModuleNotFoundError: No module named ['"](?!(?:pylint|sympy|pytest|_pytest)[.'"])''',
 project_module=r'''(?m)^(?:E\s+)?ModuleNotFoundError: No module named ['"](?:pylint|sympy|pytest|_pytest)[.'"]''',
 environment=r'(?m)^(?:E\s+)?(?:PermissionError|FileNotFoundError|OSError|MemoryError|TimeoutError):',
 syntax=r'(?m)^(?:E\s+)?(?:SyntaxError|IndentationError):', failed=r'(?m)^FAILED |^E\s+(?:assert|AssertionError)|^_+.*FAILURES',
 success=r'(?m)^(?:=+ +)?(?:\d+ failed, )?\d+ passed', assertion=r'(?m)^E\s+(?:AssertionError|assert\s)|^AssertionError:',
 pytest_error=r'(?m)^ERROR |^E\s+\w*Error:', timeout=r'(?m)^(?:.*Killed +pytest|.*Segmentation fault|.*No space left on device)')
print('AFTER_GRADE '+json.dumps({k:bool(re.search(v,s,re.I)) for k,v in patterns.items()}))
"""
official.SCRIPT+="\n/opt/paired-parser/python/bin/python3 -I -c "+shlex.quote(audit)+" >&2\n"

import fcntl
task='pylint-dev__pylint-4661'
point=next(z for z in plan['points'] if z['task']==task)
key=point['id']
require(key=='ceadc4ab43676799','point')
package=base/'maintenance-2257/packages/appdirs.py'
dep=sha(package.read_bytes())
require(dep=='83df6cdac5e19ef4c49bbf688f86d62344e86a973efd298a28d5ef3971e45627','appdirs drift')
target='/opt/miniconda3/envs/testbed/lib/python3.9/site-packages/appdirs.py'
official.SCRIPT="set -e\n/opt/miniconda3/envs/testbed/bin/python -I -B -c 'import appdirs; assert appdirs.__version__==\"1.4.4\"'\n"+official.SCRIPT
def diagnostic(args,*xs,**kw):
    if args[0]=='run':
        require(args[-2]==task and args[-1]=='pylint-dev/pylint','unrelated grade')
        pos=args.index('--entrypoint')
        args=args[:pos]+official.bind(package,target)+args[pos:]
    p=original(args,*xs,**kw)
    if args[0]=='run':
        flags=[json.loads(x[len('AFTER_GRADE '):]) for x in p.stderr.decode(errors='ignore').splitlines() if x.startswith('AFTER_GRADE ')]
        stats.append(flags[-1] if flags else {})
    return p
official.docker=diagnostic
def checked(d,case,src):
    raw=d/('prior.json' if case=='seed' else 'official.json')
    g=read(raw)
    blob=(d/src).read_bytes()
    sig=sha(raw.read_bytes())
    require(sha(blob)==g['patch_sha256'] and g['status']=='graded' and g['task']==task,'source')
    if case=='origin':
        require(sig==point['origin']['proof']['official.json'] and g['grade_id']==point['origin']['grade_id'],'origin')
    elif case=='seed':
        require(g['patch_sha256']==point['patch'],'seed')
    else:
        require(g['plan']==plan['id'] and g['point']==key and str(g['repeat'])==d.parent.parent.name and g['arm']==d.parent.name,'plan')
    dest=out/case
    path=dest/'corrected.json'
    if path.exists():
        prev=read(path)
        require(prev['original_sha256']==sig and prev['dependency_sha256']==dep,'prior changed')
        return prev['grade']['score']
    stats.clear()
    result=official.assess(ITEMS[task],blob.decode(),dest)
    flags=stats[-1] if stats else {}
    tests=result.get('tests',{})
    ok=(result.get('status')=='graded' and sum(tests.get('FAIL_TO_PASS',[]))==1
        and all(g.get(k)==result.get(k) for k in ['commit','image_id','patch_sha256','verifier','public_metadata_lock','wheel_lock'])
        and bool(flags) and not any(flags[k] for k in ('collect','external_module','timeout'))
        and (flags['failed'] or flags['success'] or flags['assertion']))
    row=dict(at=now(),plan=plan['id'],point=key,case=case,arm=g.get('arm'),repeat=g.get('repeat'),
        original_path=str(raw.relative_to(base.parent)),original_sha256=sig,original_grade_id=g['grade_id'],original_score=g['score'],
        dependency='appdirs==1.4.4',dependency_sha256=dep,target=target,flags=flags,grade=result,accepted=ok)
    save(dest/('corrected.json' if ok else 'inspect-'+result['grade_id']+'.json'),row)
    print(case,g['score'],result.get('score'),result.get('reason'),tests.get('FAIL_TO_PASS'),[k for k,v in flags.items() if v],ok,flush=True)
    return result['score'] if ok else None
if __name__=='__main__':
    os.umask(0o077)
    out.mkdir(mode=0o700,parents=True,exist_ok=True)
    lock=(out/'lock').open('a')
    fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
    orig=checked(base.parent/point['origin']['attempts_path'],'origin','submission.diff')
    seed=checked(base/'points'/key,'seed','base.diff')
    print('historical validation',orig,seed,flush=True)
    if sys.argv[1:]==['--new-grades']:
        require((orig,seed)==(0,0),'invalid failure point')
        for f in sorted((base/'runs'/key).glob('*/*/attempt-*/official.json')):
            d=f.parent
            case='-'.join(d.parts[-3:])
            checked(d,case,'workspace.diff')
        print('accepted',len(list(out.glob('*-attempt-*/corrected.json'))),flush=True)
