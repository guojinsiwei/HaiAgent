"""Send just this batch's code. Never stage credentials or results."""
import hashlib, json, subprocess, sys
from pathlib import Path
base=Path(__file__).resolve().parent
target='dsh-v4-rs200-1214-20261223'
assert base.parent.name==target
names=[p.name for p in base.glob('*.py')]
data={n:(base/n).read_text(encoding='utf-8') for n in names}
for n,t in data.items():
    if n.endswith('.py'):compile(t,n,'exec')
cmd="""from pathlib import Path as P
import os,hashlib,json,fcntl
b=P('dsh-v4-rs200-1214-20261223')
os.umask(0o077)
assert P.cwd()==P('/mnt/data3/surf3/motivation-classics-20261220')
assert b.resolve()==P.cwd()/b and json.loads((b/'design.json').read_bytes())['id']=='98f6c694c2618a38fb88bfe247de62d0d0b553b6512d9470cd85e284ad109144' and not (b/'USER-STOP').exists()
b=b/'recovery'
b.mkdir(exist_ok=True)
assert b.resolve()==P.cwd()/b
lock=(b/'repair.lock').open('a')
fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
assert not (b/'active.json').exists() and not (b/'pid').exists()
for n,t in data.items():
    assert P(n).name==n and not (b/n).is_symlink()
    if (b/n).exists() and (b/n).read_text()!=t:
        old=b/'archive'
        old.mkdir(exist_ok=True)
        (old/(n+'.'+hashlib.sha256((b/n).read_bytes()).hexdigest())).write_bytes((b/n).read_bytes())
    (b/n).write_bytes(t.encode())
assert set(data)=={p.name for p in b.glob('*.py')}
manifest=json.dumps({n:hashlib.sha256((b/n).read_bytes()).hexdigest() for n in data})
(b/'manifest.json').write_text(manifest)
print(manifest)
"""
out=subprocess.check_output(['ssh','-o','BatchMode=yes','-o','ConnectTimeout=12','-o','StrictHostKeyChecking=yes',
    'surf3-new','cd /mnt/data3/surf3/motivation-classics-20261220 && python3 -B -'],input=('data='+repr(data)+'\n'+cmd).encode())
assert json.loads(out)=={n:hashlib.sha256(t.encode()).hexdigest() for n,t in data.items()}
print('verified release',target,len(data))
