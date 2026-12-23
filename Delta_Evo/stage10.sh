#!/bin/sh
set -eu
cd /mnt/data3/surf3/delta-r9-20261216
export PYTHONPATH="$PWD:$PWD/finish"
venv/bin/python -B - <<'PY'
from engine import ROOT,check,read,digest,SOURCE
from stage import HOME,SHARED,PATTERNS
import os,shutil,train,tempfile,hashlib
from pathlib import Path
os.umask(0o077)
dest=HOME/'delta-evo-r10-20261217'
cfg=read('campaign.json')
assert not os.path.lexists(dest) and ROOT==HOME/'delta-r9-20261216' and SOURCE==cfg['source'] and cfg['inputs']==digest(train.inputs())
assert digest(cfg)=='72da5044aed35b8d02c2929f891915a91c13c8669067d1d4cbaf5934ebae57de'
assert not any((ROOT/f).exists() for f in ['HOLD','USER-STOP','STOP'])
base=HOME/'hld-delta-freeze-20261208-5e342ae55aae/snapshot/source'
assert digest({f.name:hashlib.sha256(f.read_bytes()).hexdigest() for f in base.glob('*.mjs')})=='5e342ae55aae10e97072474955bff3b8477b6f23769db232f3a8515978853bb6'
with tempfile.TemporaryDirectory(prefix='.stage-evo-',dir=HOME) as tmp:
 stage=Path(tmp)
 for pat in (*PATTERNS,'finish/*.py','finish/*.mjs'):
    if pat.startswith('frozen_delta/') or pat=='generation-2.json':continue
    for a in ROOT.glob(pat):
        if a==ROOT/'generation-2.json':continue
        check(a.resolve()==a and a.is_file(),'source')
        out=stage/a.relative_to(ROOT)
        out.parent.mkdir(parents=True,exist_ok=True)
        shutil.copyfile(a,out)
 for f in base.glob('*.mjs'):
    assert f.resolve()==f
    for name in ['native','frozen_delta']:
        (stage/name).mkdir(exist_ok=True)
        shutil.copyfile(f,stage/name/f.name)
 for n in ('assets','projects','venv'):
    assert (ROOT/n).resolve(strict=True)==SHARED/n
    (stage/n).symlink_to(SHARED/n,target_is_directory=True)
 (stage/'logs').mkdir()
 stage.rename(dest)
print('STAGED',dest,SOURCE,digest(cfg))
PY
