"""Upload only named sources, old task registration and the fixed arm. No keys."""
import hashlib,io,json,subprocess,tarfile,shlex
from pathlib import Path
here=Path(__file__).resolve().parent
work=here.parents[1]
project=work/'delta2_v2_v8p'
files={'run.py':here/'run.py','v2-plan.json':here.parent/'desktop-delta2-20261214/timing-plan.json',
       'parent-manifest.json':here.parent/'tb2-delta2-v8p-expanded-20261214/manifest.json',
       'project/scripts/monitor-ablation.mjs':work/'delta2_harness_v8p/scripts/monitor-ablation.mjs'}
for f in [*sorted(project.glob('src/*.mjs')),project/'package.json',project/'profiles/incumbent.json',project/'scripts/restore-checkpoint.mjs']:
    files['project/'+f.relative_to(project).as_posix()]=f
manifest={k:hashlib.sha256(v.read_bytes()).hexdigest() for k,v in files.items()}
assert hashlib.sha256(json.dumps([(Path(k).name,v) for k,v in manifest.items() if k.startswith('project/src/')],separators=(',',':')).encode()).hexdigest()=='f714491027dacfda64ca3234f181e3f7d385b217696413ed826c8b2ddad12393'
assert json.loads(files['parent-manifest.json'].read_bytes())['delta2_harness_v8p/scripts/monitor-ablation.mjs']==manifest['project/scripts/monitor-ablation.mjs']
files['manifest.json']=here/'manifest.json'
files['manifest.json'].write_text(json.dumps(manifest,indent=2)+'\n')
buf=io.BytesIO()
with tarfile.open(fileobj=buf,mode='w:gz') as tar:
    for name,p in files.items():
        if p.suffix=='.py':compile(p.read_bytes(),name,'exec')
        tar.add(p,name,recursive=False)
receive="""import sys,os,tarfile,hashlib,json
from pathlib import Path
os.umask(0o077)
root=Path('/mnt/data3/surf3/delta2-v2-v8p-12-20261214')
root.mkdir()
with tarfile.open(fileobj=sys.stdin.buffer,mode='r|gz') as tar:
 for member in tar:
    p=root/member.name
    assert member.isfile() and root in p.resolve().parents
    p.parent.mkdir(parents=True,exist_ok=True)
    with p.open('xb') as f:f.write(tar.extractfile(member).read())
for k,h in json.loads((root/'manifest.json').read_bytes()).items():
 assert hashlib.sha256((root/k).read_bytes()).hexdigest()==h,k
print(root,'upload verified')
"""
subprocess.run(['ssh','-o','BatchMode=yes','-o','StrictHostKeyChecking=yes','-o','ConnectTimeout=12','-J','jumpServer','surf3-new','python3 -B -c '+shlex.quote(receive)],input=buf.getvalue(),timeout=90,check=True)
