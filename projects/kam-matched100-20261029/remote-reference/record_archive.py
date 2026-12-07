"""Archive one terminated trial; all attempts stay separately addressable."""
import hashlib,json,sqlite3,tarfile,time
from pathlib import Path
ROOT=Path(__file__).resolve().parent
def archive_trial(trial):
    trial=Path(trial).resolve();assert trial.is_relative_to(ROOT.resolve())
    label='__'.join(trial.relative_to(ROOT).parts)
    out=ROOT/'archives';out.mkdir(exist_ok=True)
    target=out/(label+'.tar.gz')
    manifest=[]
    paths=[p for p in sorted(trial.rglob('*')) if p.is_file() and p.suffix not in {'.qcow2','.img','.key','.pem'} and 'secrets' not in p.parts]
    for p in paths:
        data=p.read_bytes();manifest.append(dict(path=p.relative_to(trial).as_posix(),bytes=len(data),sha256=hashlib.sha256(data).hexdigest()))
    manifest_file=out/(label+'.manifest.json')
    if target.exists():
        if manifest_file.exists() and json.loads(manifest_file.read_text())['files']==manifest:return
        label+='__revision-'+hashlib.sha256(json.dumps(manifest,sort_keys=True).encode()).hexdigest()[:16]
        target=out/(label+'.tar.gz')
        if target.exists():return
    with tarfile.open(target.with_suffix('.partial'),'w:gz',compresslevel=1) as tar:
        for p in paths:
            rel=p.relative_to(trial).as_posix()
            tar.add(p,arcname=rel,recursive=False)
    target.with_suffix('.partial').replace(target)
    (out/(label+'.manifest.json')).write_text(json.dumps(dict(created=time.time(),source=str(trial),files=manifest,
        archive_sha256=hashlib.sha256(target.read_bytes()).hexdigest(),vm_disks='retained separately at original location'),indent=2))
