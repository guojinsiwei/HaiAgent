"""Run once by stdin under the completed R8.1 root. Copy code, never credentials or jobs."""
import os,tempfile,shutil
from pathlib import Path
from stage import HOME,SHARED,PATTERNS
import engine,train
from engine import read,digest,check,ROOT
OLD=HOME/'delta-r81-complete-20261216'
TARGET=HOME/'delta-r82-20261216'
PIN='19f590999dad2c9cb13e793f838f763e7a4df560cecd7f27aaa9f57f2445ba65'
def main():
    os.umask(0o077)
    check(ROOT==Path.cwd()==OLD and not os.path.lexists(TARGET),'wrong root or already staged')
    cfg=read('campaign.json')
    check(digest(cfg)==PIN and digest(train.inputs())==cfg['inputs'],'old source drift')
    check(read('final-progress.json')['phase']=='finished' and read('progress.json')['counts']=={'scored':16}
          and not any((OLD/n).exists() for n in ('HOLD','STOP','USER-STOP')),'incomplete or held')
    with tempfile.TemporaryDirectory(dir=HOME,prefix='.r82-') as tmp:
        stage=Path(tmp)
        for pattern in (*PATTERNS,'origin8.json','plan-g2.json','finish/*.py','finish/*.mjs',
                        'glob81-lock.json','finish-protocol.json','validation81-lock.json'):
            for p in ROOT.glob(pattern):
                check(p.resolve()==p and p.is_file(),'unsafe source')
                out=stage/p.relative_to(ROOT)
                out.parent.mkdir(parents=True,exist_ok=True)
                shutil.copyfile(p,out)
        for n in ('assets','projects','venv'):
            check((ROOT/n).resolve(strict=True)==SHARED/n,'dependency drift')
            (stage/n).symlink_to(SHARED/n,target_is_directory=True)
        (stage/'logs').mkdir()
        stage.rename(TARGET)
    print('STAGED',TARGET)
if __name__=='__main__':main()
