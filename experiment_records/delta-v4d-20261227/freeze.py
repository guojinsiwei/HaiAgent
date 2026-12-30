"""Snapshot the original v4 and verify the new checkout against the historical worker hash."""
from pathlib import Path
import hashlib,json,sys,zipfile
R=Path(__file__).resolve().parent
W=R.parents[1]
original=W/'Delta_v4'
new=W/'Delta_v4D'
expected='d5ce0fbb36ecb30ca80ad7aeb4898f49b24fa48ef5f8e7b8ddc647594f1a0fea'
def sha(b):return hashlib.sha256(b).hexdigest()
def inventory(base):
    assert not base.is_symlink()
    files={}
    for p in sorted(base.rglob('*')):
        if '.git' in p.parts:continue
        assert not p.is_symlink()
        if p.is_file():files[p.relative_to(base).as_posix()]=sha(p.read_bytes())
    return files
def fingerprint(files):
    src={k[4:]:v for k,v in files.items() if k.startswith('src/') and k.endswith('.mjs')}
    return sha(json.dumps(src,sort_keys=True,separators=(',',':')).encode())
def verifyzip(z,files):
    with zipfile.ZipFile(z) as a:
        assert a.testzip() is None and len(a.namelist())==len(files)
        assert {n:sha(a.read(n))for n in a.namelist()}==files
def snapshot(base,label,files):
    z=R/(label+'.zip')
    with zipfile.ZipFile(z,'x',compression=zipfile.ZIP_DEFLATED)as a:
        for n in files:a.write(base/n,n)
    verifyzip(z,files)
    meta=dict(source=fingerprint(files),archive=z.name,sha256=sha(z.read_bytes()),files=files)
    with (R/(label+'.json')).open('x')as f:json.dump(meta,f,indent=2)
    print(label,len(files),meta['source'],meta['sha256'])
if __name__=='__main__':
    parent=inventory(original)
    assert len(parent)==54 and fingerprint(parent)==expected
    if sys.argv[1:]==['baseline']:
        assert not new.exists()
        snapshot(original,'delta-v4-d5ce0fbb',parent)
        new.mkdir()
        with zipfile.ZipFile(R/'delta-v4-d5ce0fbb.zip')as f:f.extractall(new)
        assert inventory(new)==parent
    else:
        before=json.loads((R/'delta-v4-d5ce0fbb.json').read_text())
        assert parent==before['files'] and sha((R/before['archive']).read_bytes())==before['sha256']
        verifyzip(R/before['archive'],parent)
        current=inventory(new)
        print('v4 unchanged. v4D',fingerprint(current),'files',len(current))
        if sys.argv[1:]==['release']:snapshot(new,'delta-v4d-rc1',current)
