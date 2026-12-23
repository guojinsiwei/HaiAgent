"""Run from the pinned R7.1 folder. No prior experiment is edited."""
from pathlib import Path
import json
import os
import tempfile
from stage import HOME, SHARED, PATTERNS, digest, require
import train

BASE=HOME/'delta-r71-20261216'
DEST=HOME/'delta-r8-20261216'
PIN='2cae22aa156c04ac0b0032be517b1065d8706c810524974526ad3de7175f0861'
def stage():
    os.umask(0o077)
    require(Path.cwd()==BASE and not os.path.lexists(DEST),'not a new R8 tree')
    old=json.loads((BASE/'campaign.json').read_bytes())
    require(digest(old)==PIN and digest(train.inputs())==old['inputs'],'source drift')
    require(not (BASE/'HOLD').exists() and not json.loads((BASE/'progress.json').read_bytes())['active'],'hold or active')
    with tempfile.TemporaryDirectory(dir=HOME,prefix='.stage-r8-') as folder:
        root=Path(folder)
        for pattern in PATTERNS:
            for path in BASE.glob(pattern):
                require(path.resolve()==path and path.is_file(),'unsafe path')
                out=root/path.relative_to(BASE)
                out.parent.mkdir(exist_ok=True,parents=True)
                out.write_bytes(path.read_bytes())
        for name in ('assets','projects','venv'):
            require((BASE/name).resolve(strict=True)==SHARED/name,'shared dependency changed')
            (root/name).symlink_to(SHARED/name,target_is_directory=True)
        (root/'logs').mkdir()
        (root/'origin8.json').write_text(json.dumps(dict(base=str(BASE),campaign=PIN,inputs=old['inputs'])))
        require(not os.path.lexists(DEST),'target exists')
        root.rename(DEST)
    print('staged', DEST)
if __name__=='__main__':stage()
