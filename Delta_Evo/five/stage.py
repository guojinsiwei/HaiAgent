"""Stage a clean runtime from the completed R11 control. Run from the 16-pair root."""
from pathlib import Path
import os, shutil, tempfile
import engine, train, experiment10 as ex
from engine import ROOT, read, digest, check
os.umask(0o077)
check(ROOT==Path.cwd() and ROOT.name=='delta-evo-r11-16-20261217','source path')
baseline=read('campaign.json')
check(digest(baseline)=='39c675849cd617ae156df6acb70d95c2d8a2dfa6704deb09c0dcc163ec264004'
      and baseline['source']==ex.signature() and baseline['evolution']==digest(read('evolved11.json'))
      and read('progress.json')['status']=='complete','source pin')
dest=ROOT.parent/'delta-five-20261217'
dest.mkdir(mode=0o700,exist_ok=True)
check(dest.resolve()==dest and not (dest/'core').exists(),'existing study')
files={ROOT/p for p in train.inputs()['hashes']}
for pattern in ('native/*.mjs','finish/*.mjs','finish/*.py','gym_ready.json','gym_manifest.json',
                'delta2_evo/datasets/*-index.json','delta2_evo/package.json','delta2_evo/datasets/pilot.json',
                'delta2_evo/profiles/v2.json','ops/transport*.py','ops/*.mjs','ops/observe11.py','evolved11.json'):
    files.update(ROOT.glob(pattern))
with tempfile.TemporaryDirectory(dir=dest,prefix='.staging-') as folder:
    tmp=Path(folder)
    for p in files:
        check(p.is_file() and p.resolve()==p,'unexpected file')
        q=tmp/p.relative_to(ROOT)
        q.parent.mkdir(parents=True,exist_ok=True)
        shutil.copyfile(p,q)
    for name in ('projects','assets','venv'):
        path=(ROOT/name).resolve(strict=True)
        check(path==ROOT.parent/'delta2-evo-pilot-20261214'/name,'assets')
        (tmp/name).symlink_to(path)
    for name in ('logs','runs','plans','probes'):
        (tmp/name).mkdir()
    tmp.rename(dest/'core')
print('STAGED',dest/'core',len(files))
