"""Upload exactly the v8p source and locked evaluation roster, without credentials."""
from pathlib import Path
import hashlib, io, json, shlex, subprocess, sys, tarfile
HERE=Path(__file__).resolve().parent
WORK=HERE.parents[1]
PROJECT=WORK/'delta2_harness_v8p'
COMMON=WORK/'delta2_adaptive/scripts'
files={n:HERE/n for n in ['expand.py','selection.json']}
files['usage_patch.py']=HERE.parent/'tb2-delta2-harness-v8-20261214'/'usage/usage_patch.py'
for p in [PROJECT/'package.json',*PROJECT.glob('src/*.mjs'),
          *PROJECT.glob('evolution/*.mjs'),PROJECT/'scripts/stage-v8.py',
          PROJECT/'scripts/monitor-ablation.mjs',PROJECT/'scripts/restore-checkpoint.mjs',PROJECT/'scripts/validate-study.mjs',
          *(COMMON/n for n in ('stage-tb2.py','monitor_ablation.py','overlap_capacity.py','timing_ingress.py'))]:
    files[p.relative_to(WORK).as_posix()]=p
data=io.BytesIO()
manifest={}
with tarfile.open(mode='w:gz',fileobj=data) as ar:
    for name,p in sorted(files.items()):
        if p.suffix=='.py':compile(p.read_bytes(),name,'exec')
        manifest[name]=hashlib.sha256(p.read_bytes()).hexdigest()
        ar.add(p,name,recursive=False)
    (HERE/'manifest.json').write_text(json.dumps(manifest,indent=2)+'\n',encoding='utf8')
    ar.add(HERE/'manifest.json','manifest.json',recursive=False)
print('Source files',len(manifest),'archive bytes',len(data.getvalue()),flush=True)
if sys.argv[1]=='check':sys.exit(0)
assert sys.argv[1]=='upload'
receive="""
import sys,hashlib,tarfile,json,os
from pathlib import Path
os.umask(0o077)
root=Path('/mnt/data3/surf3/delta2-harness-v8p-20261214')
root.mkdir()
with tarfile.open(fileobj=sys.stdin.buffer,mode='r|gz') as ar:
    for m in ar:
        dest=root/m.name
        assert m.isfile() and root in dest.resolve().parents
        dest.parent.mkdir(parents=True,exist_ok=True)
        with dest.open('xb') as f:f.write(ar.extractfile(m).read())
for name,h in json.loads((root/'manifest.json').read_bytes()).items():
    assert hashlib.sha256((root/name).read_bytes()).hexdigest()==h
print('Verified',root)
"""
cmd=['ssh','-o','BatchMode=yes','-o','StrictHostKeyChecking=yes','-o','ConnectTimeout=12',
     '-J','jumpServer','surf3-new','python3 -B -c '+shlex.quote(receive)]
subprocess.run(cmd,check=True,input=data.getvalue(),timeout=80)
