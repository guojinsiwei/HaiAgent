"""Dedicated, immutable six-job correction. Source scores, HOLD and old ledgers stay intact."""
from pathlib import Path
import os,tempfile,shutil,fcntl
from engine import ROOT,read,digest,check,save
import experiment10 as ex,train

def stage():
    check(ROOT==Path.cwd() and ROOT.name=='delta-evo-r11-20261217','not R11')
    cfg=read('campaign.json')
    check(digest(cfg)=='47a91d609d850b0f12e01d6f4989daed4963c878f0a512d3650d0989bb17f716' and
          ex.signature()==cfg['source'] and digest(read('HOLD'))==
          '648fa79b10ed04754138304debc2bb14958227e4b3938d828a08e4836a049e88' and
          not any(os.path.lexists(k) for k in ('USER-STOP','STOP','repair11-started.json')),
          'source state changed')
    out=ROOT.with_name(ROOT.name+'-repair1')
    check(not os.path.lexists(out),'existing recovery')
    src=[ROOT/k for k in train.inputs()['hashes']]
    for pat in ('native/*.mjs','finish/*.mjs','finish/*.py','gym_ready.json','gym_manifest.json',
                'delta2_evo/datasets/*-index.json','delta2_evo/package.json','delta2_evo/datasets/pilot.json',
                'delta2_evo/profiles/v2.json','ops/transport10.py','ops/relay_alias10.mjs','ops/test_recovery10.mjs',
                'ops/transport_g2.py','ops/alias_g2.mjs','ops/test_g2.mjs','ops/observe11.py','evolved11.json'):
        src.extend(ROOT.glob(pat))
    with tempfile.TemporaryDirectory(dir=ROOT.parent,prefix='.stage-repair11-') as tmp:
        d=Path(tmp)
        for f in sorted(set(src)):
            check(f.is_file() and f.resolve()==f,'unexpected source')
            q=d/f.relative_to(ROOT)
            q.parent.mkdir(exist_ok=True,parents=True)
            shutil.copyfile(f,q)
        for name in ('projects','venv','assets'):
            path=(ROOT/name).resolve(strict=True)
            check(path==ROOT.parent/'delta2-evo-pilot-20261214'/name,'unexpected asset')
            (d/name).symlink_to(path,target_is_directory=True)
        (d/'logs').mkdir()
        d.rename(out)
    print(out,len(set(src)))

if __name__=='__main__':
    os.umask(0o077)
    with open('stage-recovery11.lock','a') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        stage()
