"""Archive the finite study after completion; never reads credentials or calls models."""
from pathlib import Path
import hashlib,json,sqlite3,tarfile
r=Path(__file__).resolve().parent
progress=json.loads((r/'live-progress.json').read_bytes())
assert progress['status'] in ('finished','stopped_early')
with sqlite3.connect('file:'+str(r/'budget.sqlite')+'?mode=ro',uri=True) as src:
    with sqlite3.connect(r/'budget-final.sqlite') as dst:src.backup(dst)
roots=['captures','preflight-r3','offline-r2','live','blind-review']
names=['authorization.json','study-source-lock.json','runtime-resource-completion.json',
       'replay-source-lock.json','live-progress.json','live-status.json','launch.json',
       'launch.stdout.log','launch.stderr.log','budget-final.sqlite','blind-mapping.json',
       'PLAN.txt','QUALITY-RUBRIC.txt','trajectory-inventory.json','formal-inventory.json',
       'final-verification.json']
files=[]
for name in roots:
    files.extend(p for p in (r/name).rglob('*') if p.is_file() and not p.is_symlink())
files.extend(r/n for n in names if (r/n).is_file())
files.extend(p for p in r.iterdir() if p.suffix in ('.py','.mjs'))
files=sorted(set(files))
manifest={str(p.relative_to(r)):hashlib.sha256(p.read_bytes()).hexdigest() for p in files}
(r/'result-manifest.json').write_text(json.dumps(manifest,indent=2)+'\n')
with tarfile.open(r/'result-evidence.tar.gz','w:gz') as archive:
    for p in files+[r/'result-manifest.json']:archive.add(p,arcname=str(p.relative_to(r)),recursive=False)
print(json.dumps({'files':len(files),'archive_bytes':(r/'result-evidence.tar.gz').stat().st_size,
                  'archive_sha256':hashlib.sha256((r/'result-evidence.tar.gz').read_bytes()).hexdigest()}))
