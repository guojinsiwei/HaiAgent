#!/bin/sh
# One-time source staging on surf3. Kept outside the frozen experiment's source tree.
set -eu
cd /mnt/data3/surf3/delta-r83-20261216
export PYTHONPATH="$PWD:$PWD/finish"
venv/bin/python -B - <<'PY'
from engine import ROOT,check,read,digest,SOURCE
from stage import HOME,SHARED,PATTERNS
import os,shutil,train,tempfile
os.umask(0o077)
dest=HOME/'delta-r9-20261216'
cfg=read('campaign.json')
assert not os.path.lexists(dest) and ROOT==HOME/'delta-r83-20261216' and SOURCE==cfg['source'] and cfg['inputs']==digest(train.inputs())
assert not any((ROOT/f).exists() for f in ['HOLD','USER-STOP','STOP'])
with tempfile.TemporaryDirectory(prefix='.staging-r9-',dir=HOME) as tmp:
 from pathlib import Path
 stage=Path(tmp)
 for pat in (*PATTERNS,'origin8.json','plan-g2.json','finish/*.py','finish/*.mjs','glob81-lock.json','finish-protocol.json','validation81-lock.json'):
    for a in ROOT.glob(pat):
        check(a.resolve()==a and a.is_file(),'source')
        out=stage/a.relative_to(ROOT)
        out.parent.mkdir(parents=True,exist_ok=True)
        shutil.copyfile(a,out)
 for n in ('assets','projects','venv'):
    assert (ROOT/n).resolve(strict=True)==SHARED/n
    (stage/n).symlink_to(SHARED/n,target_is_directory=True)
 (stage/'logs').mkdir()
 stage.rename(dest)
print('STAGED',dest,SOURCE,digest(cfg))
PY
