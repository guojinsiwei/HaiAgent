"""Run once from the completed R11 transport repair tree. Copy no jobs or logs."""
from pathlib import Path
import os,shutil,tempfile
from engine import ROOT,read,check,digest
from experiment10 import signature
from build10 import fp
import train

def main():
    os.umask(0o077)
    cfg=read('campaign.json')
    check(ROOT==Path.cwd() and ROOT.name=='delta-evo-r11-20261217-repair1' and
          digest(cfg)=='1f5957a9f6693f284f93c95df6bfa487582f101880a0041d0b0786048a114f18'
          and signature()==cfg['source'] and read('progress.json')['status']=='complete'
          and read('evaluation11-results.json')['matched']==8,'prior study incomplete')
    dest=ROOT.parent/'delta-evo-r11-16-20261217'
    check(not os.path.lexists(dest),'already staged')
    files=[ROOT/k for k in train.inputs()['hashes']]
    for pattern in ('native/*.mjs','finish/*.mjs','finish/*.py','gym_ready.json','gym_manifest.json',
                    'delta2_evo/datasets/*-index.json','delta2_evo/package.json','delta2_evo/datasets/pilot.json',
                    'delta2_evo/profiles/v2.json','ops/transport*.py','ops/*.mjs','ops/observe11.py','evolved11.json'):
        files.extend(ROOT.glob(pattern))
    with tempfile.TemporaryDirectory(dir=ROOT.parent,prefix='.extend16-') as folder:
        tmp=Path(folder)
        for f in sorted(set(files)):
            check(f.resolve()==f and f.is_file(),'non-file input')
            out=tmp/f.relative_to(ROOT)
            out.parent.mkdir(exist_ok=True,parents=True)
            shutil.copyfile(f,out)
        for key in ('assets','projects','venv'):
            path=(ROOT/key).resolve(strict=True)
            check(path==ROOT.parent/'delta2-evo-pilot-20261214'/key,'asset drift')
            (tmp/key).symlink_to(path,target_is_directory=True)
        check(fp(tmp/'native')==cfg['baseline'] and fp(tmp/'frozen_delta')==cfg['candidate'],'copy failed')
        (tmp/'logs').mkdir()
        tmp.rename(dest)
    print('STAGED',dest,len(set(files)))

if __name__=='__main__':main()
