"""Extract only the hash-checked test fixture modules from the local Delta archive."""
import hashlib,json,sys,zipfile
from pathlib import Path
root=Path(__file__).resolve().parents[1]
src=Path(sys.argv[1]) if len(sys.argv)>1 else Path.home()/'Desktop/DELTA-20261208-5e342ae55aae.zip'
with zipfile.ZipFile(src) as z:
    blobs={Path(n).name:z.read(n) for n in z.namelist() if '/source/' in '/'+n and n.endswith('.mjs')}
payload={k:hashlib.sha256(v).hexdigest() for k,v in blobs.items()}
if hashlib.sha256(json.dumps(payload,sort_keys=True,separators=(',',':')).encode()).hexdigest()!='5e342ae55aae10e97072474955bff3b8477b6f23769db232f3a8515978853bb6':
    raise ValueError('wrong Delta source')
dest=root/'.test-base'
dest.mkdir(exist_ok=True)
for k,v in blobs.items():
    path=dest/k
    if path.exists():
        if path.read_bytes()!=v:raise RuntimeError('changed file '+k)
    else:
        with path.open('xb') as f:f.write(v)
print('Verified',len(blobs),'native modules')
