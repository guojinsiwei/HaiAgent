from pathlib import Path
import hashlib,json,tarfile
r=Path(__file__).resolve().parent
p=r/'result-evidence.tar.gz'
assert hashlib.sha256(p.read_bytes()).hexdigest()=='d0203283128bb107fc4f9594c32a3525a3487d6303c9a17efb961a284a52da59'
dest=r/'result-evidence';dest.mkdir(exist_ok=False)
with tarfile.open(p) as archive:
    for member in archive.getmembers():
        assert member.isfile() and (dest/member.name).resolve().is_relative_to(dest.resolve())
    archive.extractall(dest,filter='data')
manifest=json.loads((dest/'result-manifest.json').read_bytes())
for name,digest in manifest.items():assert hashlib.sha256((dest/name).read_bytes()).hexdigest()==digest,name
print(json.dumps({'verified_files':len(manifest),'archive_sha256':hashlib.sha256(p.read_bytes()).hexdigest()}))
