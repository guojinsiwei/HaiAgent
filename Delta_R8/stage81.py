"""Run on the R8 retry host using stdin. Leave the live campaign byte-identical."""
from stage import PATTERNS, SHARED
from engine import ROOT,check,digest,read
import os, tempfile, train
from pathlib import Path
PIN='906dbd3c9fca44ae2047d3792db5e14d552dbd91a82e78f52975493cb54bdbba'

def stage(recovery=False,completion=False):
    os.umask(0o077)
    check(ROOT==Path('/mnt/data3/surf3/delta-r8-retry1-20261216'),'parent')
    cfg=read('campaign.json')
    check(digest(cfg)==PIN and digest(train.inputs())==cfg['inputs'],'parent changed')
    target=ROOT.with_name('delta-r81-recovery-20261216' if recovery else 'delta-r81-20261216')
    if completion:
        check(digest(read('runs/1216518ab34e853ae5eb/outcome.json'))==
              'eefeaa5b0df8ad7498a8523c4a7c6622eb64ed54811005599ac0247d28c38829','original mypy attempt')
        target=ROOT.with_name('delta-r81-complete-20261216')
    if recovery:
        check(digest(read('runs/7ea99ad4d23f9057a5a4/outcome.json'))==
            '4e8008617b977b0ba90aaec57adb77eb3585eec275b23170e965812c024a9036','incident')
    check(not os.path.lexists(target) and not (ROOT/'HOLD').exists(),'existing stage or hold')
    with tempfile.TemporaryDirectory(dir=ROOT.parent,prefix='.delta81-') as path:
        tmp=Path(path)
        for pat in (*PATTERNS,'origin8.json','plan-g2.json'):
            for src in ROOT.glob(pat):
                check(src.resolve()==src and src.is_file(),'unexpected symlink')
                dst=tmp/src.relative_to(ROOT)
                dst.parent.mkdir(exist_ok=True,parents=True)
                dst.write_bytes(src.read_bytes())
        for name in ('assets','projects','venv'):
            check((ROOT/name).resolve(strict=True)==SHARED/name,'dependency drift')
            (tmp/name).symlink_to(SHARED/name,target_is_directory=True)
        (tmp/'logs').mkdir()
        tmp.rename(target)
    print(target)
if __name__=='__main__':
    import sys
    stage(sys.argv[1:]==['--recovery'], sys.argv[1:]==['--complete'])
