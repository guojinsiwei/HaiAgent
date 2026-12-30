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
flags={k:bool(re.search(v,s,re.I)) for k,v in patterns.items()}
report=next(iter(json.loads(Path('/logs/verifier/report.json').read_text()).values()))
fp=report['tests_status']['FAIL_TO_PASS']
failed=fp.get('failure',[])
flags['apply_conflict']=bool(re.search(r'(?im)^(?:error: )?(?:patch failed:|.*patch does not apply|.*already exists in working directory|.*saving rejects to file|Hunk #\d+ FAILED)',s))
flags['missing_count']=sum(not any(x in s for x in (name,name.split('::')[-1])) for name in failed)
flags['fails_in_log']=sum(bool(re.search('(?im)^.*(?:FAILED|ERROR|FAIL|_+ ) .*'+re.escape(name.split('::')[-1])+r'|^.*'+re.escape(name.split('::')[-1])+r'.*(?:FAILED|ERROR| FAIL| F$)',s)) for name in failed)
flags['success_f2p']=len(fp.get('success',[]))
flags['fail_f2p']=len(failed)
print('AFTER_GRADE '+json.dumps(flags))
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
plain=official.SCRIPT
official.SCRIPT="set -e\n/opt/miniconda3/envs/testbed/bin/python -I -B -c 'import appdirs; assert appdirs.__version__==\"1.4.4\"'\n"+official.SCRIPT
def diagnostic(args,*xs,**kw):
    if args[0]=='run' and args[-2]==task:
        require(args[-1]=='pylint-dev/pylint','unrelated grade')
        args=[(extra if a==plain else a) for a in args]
        pos=args.index('--entrypoint')
        args=args[:pos]+official.bind(package,target)+args[pos:]
    p=original(args,*xs,**kw)
    if args[0]=='run':
        flags=[json.loads(x[len('AFTER_GRADE '):]) for x in p.stderr.decode(errors='ignore').splitlines() if x.startswith('AFTER_GRADE ')]
        stats.append(flags[-1] if flags else {})
    return p
extra=official.SCRIPT
official.SCRIPT=plain
official.docker=diagnostic

if __name__=='__main__':
    os.umask(0o077)
    dest=base/'maintenance-2257'/'verify-sample'
    dest.mkdir(exist_ok=False)
    for pt in plan['points']:
        fs=sorted((base/'runs'/pt['id']).glob('*/*/attempt-*/official.json'))
        for n in (0,1):
            candidates=[f for f in fs if read(f)['score']==n and read(f)['patch_sha256']!=pt['patch'] and (f.parent/'workspace.diff').stat().st_size]
            if not candidates:continue
            f=next((f for f in candidates if re.search(rb'(?m)^\+\+\+ b/(?:.*?/)?test', (f.parent/'workspace.diff').read_bytes())),candidates[0])
            g=read(f)
            d=dest/g['grade_id']; b=(f.parent/'workspace.diff').read_bytes()
            require(sha(b)==g['patch_sha256'],'patch')
            stats.clear()
            r=official.assess(ITEMS[pt['task']],b.decode(),d)
            fl=stats[-1] if stats else {}
            save(d/'verified.json',dict(grade=g['grade_id'],patch=sha(b),stats=fl,match=g['tests']==r.get('tests')))
            print(pt['task'],n,r.get('score'),r.get('tests')==g['tests'],{k:x for k,x in fl.items() if k in ('apply_conflict','collect','missing_count','fail_f2p','fails_in_log','success_f2p')},flush=True)
