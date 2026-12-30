"""Send just this batch's code. Never stage credentials or results."""
import hashlib, json, subprocess, sys
from pathlib import Path
base=Path(__file__).resolve().parent
target='hard-fork-relay-20261224'
assert base.name==target
names=['infra_tb.py','relay_tb.py','worker.mjs','conditions.mjs','route.yml','settings200.py','points_mix.py','mixed_app.py','mixed_ants.py','mixed_tb.py',
       'dispatch.py','host.py','fork_gate.py','bank_tb.py','bank_index.json','limit200.py','status.py','run.py','checkpoint.py','watch.py','cohort.json']
names=[n for n in names if (base/n).is_file() or n=='limit200.py']
if sys.argv[1:]==['basic']:
    names=['infra_tb.py','mixed_tb.py','relay_tb.py']
elif sys.argv[1:]==['probe']:
    names=['infra_tb.py','relay_tb.py']
names.extend(p.name for p in sorted(base.iterdir()) if p.name.startswith(('long','app','tb_')) and p.suffix in ('.py','.json') and p.name not in names)
source=base.parent/'dsh-v4-rs200-official-20261223-r2'
data={n:((base if (base/n).is_file() else source)/n).read_text(encoding='utf-8') for n in names}
for n,t in data.items():
    if n.endswith('.py'):compile(t,n,'exec')
cmd="""from pathlib import Path as P
import os,hashlib,json,fcntl
b=P('hard-fork-relay-20261224')
os.umask(0o077)
assert P.cwd()==P('/EXAMPLE_WORKSPACE/motivation-classics-20261220')
b.mkdir(exist_ok=True)
assert b.resolve()==P.cwd()/b and not (b/'runs').exists() and not (b/'USER-STOP').exists()
guard=(b/'queue.lock').open('a')
fcntl.flock(guard,fcntl.LOCK_EX|fcntl.LOCK_NB)
lock=(b/'campaign.lock').open('a')
fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
assert not (b/'runs').exists() and not (b/'design.json').exists() and not (b/'validation').exists() and not (b/'launched.json').exists()
for n,t in data.items():
    assert P(n).name==n and not (b/n).is_symlink()
    if (b/n).exists() and (b/n).read_text()!=t:
        old=b/'archive'
        old.mkdir(exist_ok=True)
        (old/(n+'.'+hashlib.sha256((b/n).read_bytes()).hexdigest())).write_bytes((b/n).read_bytes())
    (b/n).write_bytes(t.encode())
print(json.dumps({n:hashlib.sha256((b/n).read_bytes()).hexdigest() for n in data}))
"""
out=subprocess.check_output(['ssh','-o','BatchMode=yes','-o','ConnectTimeout=12','-o','StrictHostKeyChecking=yes',
    'research-host.invalid','cd /EXAMPLE_WORKSPACE/motivation-classics-20261220 && python3 -B -'],input=('data='+repr(data)+'\n'+cmd).encode())
assert json.loads(out)=={n:hashlib.sha256(t.encode()).hexdigest() for n,t in data.items()}
print('verified release',target,len(data))
