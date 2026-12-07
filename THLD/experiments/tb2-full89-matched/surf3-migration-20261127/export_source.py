"""Read-only, secret-free stream of frozen THLD and historical benchmark assets."""
from pathlib import Path
import json,sys,tarfile,subprocess,re
H=Path('/mnt/sdb/home/lizh639')
P=H/'thld-tb2-full89-matched-20261126'
E=P/'environment-recovery-20261126'
d=json.loads((P/'ready.json').read_text())
mode=sys.argv[1]
def filt(info):
    if '__pycache__' in info.name.split('/') or info.name.endswith('.pyc'):return None
    return info
with tarfile.open(fileobj=sys.stdout.buffer,mode='w|gz',compresslevel=1) as t:
    def add(p,n):t.add(p,arcname=n,filter=filt)
    if mode=='control':
        for n in ['agents.py','worker.py','entry_harbor.py','environment_start.py']:add(E/n,n)
        for n in ['runtime.tar.gz','ready.json','source.json','entry.mjs']:add(P/n,n)
        sp=H/'tb2-hld-v9-failed8-20261022/venv/lib/python3.12/site-packages'
        add(sp,'site-packages')
        for b in d['batches']:
            base=Path(b['base']);prefix='benchmarks/'+base.name
            for n in ['lifecycle_guard.py','verifier_setup.py','submission_snapshot.py','storage.py','image_readiness.py','tasks.json','protocol.json','budget-profile.json','dependencies/network_proxy.py','dependencies/official/tasks']:
                add(base/n,prefix+'/'+n)
        for s in d['tasks']:
            base=Path(s['base']);prefix='benchmarks/'+base.name
            add(Path(s['image_check']),'image-checks/'+s['task']+'.json')
            for n in ['source.json','ready.json']:
                p=base/'image-cache'/s['task']/n
                if p.exists():add(p,prefix+'/image-cache/'+s['task']+'/'+n)
    elif mode=='dependencies':
        for s in d['tasks']:
            base=Path(s['base']);prefix='benchmarks/'+base.name+'/dependency-cache/'+s['task']
            for n in ['ready.json','dependencies.tar']:add(base/'dependency-cache'/s['task']/n,prefix+'/'+n)
    elif mode=='skopeo':
        add(Path('/usr/bin/skopeo'),'tools/skopeo.real')
        libs=re.findall(r'(/[^\s()]+)',subprocess.check_output(['ldd','/usr/bin/skopeo'],text=True))
        for lib in dict.fromkeys(libs):
            add(Path(lib).resolve(),'tools/skopeo-libs/'+Path(lib).name)
        for p in [Path('/etc/containers/policy.json'),Path('/etc/containers/registries.conf')]:
            if p.exists():add(p,'tools/'+p.name)
    else:raise ValueError(mode)
