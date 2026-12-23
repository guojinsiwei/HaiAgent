"""Seal precisely the Delta v4 ES modules. Run locally; inputs never include keys."""
from pathlib import Path
from hashlib import sha256
import json,tarfile,io,re
root=Path(__file__).resolve().parent
src=root.parents[1]/'Delta_v4/src'
assert src.is_dir()
files={p.name:p.read_bytes() for p in sorted(src.glob('*.mjs'))}
assert 'plugin.mjs' in files and len(files)>=44 and all(re.fullmatch(r'[A-Za-z0-9_.-]+\.mjs',n) for n in files)
assert not any(p.is_symlink() or p.is_dir() or p.suffix!='.mjs' for p in src.iterdir())
pin={name:sha256(data).hexdigest() for name,data in files.items()}
raw=json.dumps(pin,separators=(',',':'),sort_keys=True).encode()
source=sha256(raw).hexdigest()
assert source=='d5ce0fbb36ecb30ca80ad7aeb4898f49b24fa48ef5f8e7b8ddc647594f1a0fea' and len(files)==45
with tarfile.open(root/'src.tar.gz','w:gz') as bundle:
    for name,data in list(files.items())+[('index.json',raw)]:
        info=tarfile.TarInfo(name);info.size=len(data);info.mode=0o444
        bundle.addfile(info,io.BytesIO(data))
(root/'source.json').write_bytes(raw)
print(source)
