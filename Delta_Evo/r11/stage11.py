"""Stage only pinned source, dataset indices and transport fixes. Never copy runs."""
import hashlib, os, shutil, tempfile
from pathlib import Path
import train
from engine import ROOT, read, check, digest
from experiment10 import signature
from build10 import fp

def stage():
    os.umask(0o077)
    cfg=read('campaign.json')
    check(ROOT==Path.cwd() and ROOT.name=='delta-evo-r10-20261217','wrong source')
    check(digest(cfg)=='4b58b19614e7025cf5dfe1b5a14fbcf09be5a5d157cc05c801d7da01d4e667a3' and
          cfg['source']==signature() and fp(ROOT/'native')==cfg['baseline'],'source mismatch')
    dest=ROOT.parent/'delta-evo-r11-20261217'
    check(not os.path.lexists(dest),'existing experiment')
    src=[ROOT/p for p in train.inputs()['hashes']]
    for pat in ['native/*.mjs','finish/*.mjs','finish/*.py','gym_ready.json','gym_manifest.json',
                'delta2_evo/datasets/*-index.json','delta2_evo/package.json',
                'delta2_evo/datasets/pilot.json','delta2_evo/profiles/v2.json',
                'ops/feedback10.py','ops/transport10.py','ops/relay_alias10.mjs','ops/test_recovery10.mjs',
                'ops/transport_g2.py','ops/alias_g2.mjs','ops/test_g2.mjs']:
        src.extend(ROOT.glob(pat))
    with tempfile.TemporaryDirectory(dir=ROOT.parent,prefix='.r11-stage-') as tmp:
        base=Path(tmp)
        for f in sorted(set(src)):
            check(f.is_file() and f.resolve()==f,'unsafe source path')
            out=base/f.relative_to(ROOT)
            out.parent.mkdir(parents=True,exist_ok=True)
            shutil.copyfile(f,out)
        for n in ('assets','venv','projects'):
            target=(ROOT/n).resolve(strict=True)
            check(target==ROOT.parent/'delta2-evo-pilot-20261214'/n,'unexpected shared folder')
            (base/n).symlink_to(target,target_is_directory=True)
        (base/'logs').mkdir()
        (base/'ops').mkdir(exist_ok=True)
        check(fp(base/'native')==cfg['baseline'] and fp(base/'frozen_delta')==cfg['candidate'],'copy drift')
        base.rename(dest)
    print('STAGED',dest,len(set(src)))

if __name__=='__main__':stage()
