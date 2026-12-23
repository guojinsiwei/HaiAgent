"""Copy a sealed bundle of three methods and the study harness, without credentials."""
import hashlib, io, json, shlex, subprocess, sys, tarfile
from pathlib import Path
here = Path(__file__).resolve().parent
repo = here.parents[1]
project = repo/'delta_v3'
desktop = here.parent/'desktop-delta2-20261214'
original = repo/'HLD_v7_evidence_delta/frozen/DELTA-20261208-5e342ae55aae/source'
paths = {'delta':original, 'v2':desktop/'project/src', 'v3':project/'src'}
files = {'run.py':here/'run.py','status.py':here/'status.py','v2-plan.json':desktop/'timing-plan.json',
         'parent-manifest.json':here.parent/'tb2-delta2-v8p-expanded-20261214/manifest.json',
         'project/scripts/monitor-ablation.mjs':here/'monitor-ablation.mjs',
         'project/package.json':project/'package.json',
         'project/scripts/restore-checkpoint.mjs':project/'scripts/restore-checkpoint.mjs'}
ids = {}
for arm, path in paths.items():
    sources = {}
    for f in sorted(path.glob('*.mjs')):
        sources[f.name] = hashlib.sha256(f.read_bytes()).hexdigest()
        files[('project' if arm=='v3' else arm)+'/src/'+f.name] = f
    ids[arm]=hashlib.sha256(json.dumps(sources if arm=='delta' else sorted(sources.items()),separators=(',',':')).encode()).hexdigest()
print(ids,flush=True)
assert ids['delta']=='5e342ae55aae10e97072474955bff3b8477b6f23769db232f3a8515978853bb6'
assert ids['v2']=='c063151d04f7f77cf3540e77150a84f83165bec712f0cb02099ae9364bc23ccf'
manifest={k:hashlib.sha256(v.read_bytes()).hexdigest() for k,v in files.items()}
files['manifest.json']=here/'manifest.json'
files['manifest.json'].write_bytes((json.dumps(manifest,indent=2)+'\n').encode())
buf=io.BytesIO()
with tarfile.open(fileobj=buf,mode='w:gz') as archive:
    for name,p in files.items():
        if p.suffix=='.py':compile(p.read_bytes(),name,'exec')
        archive.add(p,name,recursive=False)
if '--check' in sys.argv: sys.exit(0)
receive="""import sys,os,tarfile,hashlib,json
from pathlib import Path
os.umask(0o077)
root=Path('/mnt/data3/surf3/delta-v3-12-20261218')
dest=root.parent/('tb2-'+root.name)
assert not (dest/'launch-once.marker').exists() and not (root/'STOP').exists()
root.mkdir(exist_ok=True)
with tarfile.open(fileobj=sys.stdin.buffer,mode='r|gz') as tar:
 for member in tar:
    p=root/member.name
    assert member.isfile() and root in p.resolve().parents and not p.is_symlink()
    p.parent.mkdir(parents=True,exist_ok=True)
    data=tar.extractfile(member).read()
    if p.exists() and p.read_bytes()==data:continue
    assert not dest.exists()
    p.write_bytes(data)
for k,h in json.loads((root/'manifest.json').read_bytes()).items():
 assert hashlib.sha256((root/k).read_bytes()).hexdigest()==h,k
print(root,'upload verified')
"""
subprocess.run(['ssh','-o','BatchMode=yes','-o','StrictHostKeyChecking=yes','-o','ConnectTimeout=12','surf3-new','python3 -B -c '+shlex.quote(receive)],input=buf.getvalue(),timeout=90,check=True)
