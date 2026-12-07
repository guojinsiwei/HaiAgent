"""Package explicit code/config/frozen files; exclude credentials and run artifacts."""
import hashlib,json,tarfile
from pathlib import Path
R=Path(__file__).resolve().parent
files=[p for p in R.iterdir() if p.is_file() and (p.suffix=='.py' or p.name in ['AGENTS.md','experiment.json','jobs.json','model-config.json','selection-lock.json','source-lock.json'])]
files.extend(R/'SUZ'/n for n in json.loads((R/'source-lock.json').read_text())['files'])
files.extend(p for p in (R/'cohorts').rglob('*') if p.is_file())
archive=R/'deployment.tar.gz'
with tarfile.open(archive,'w:gz') as tar:
    for p in sorted(files):
        assert p.resolve().is_relative_to(R.resolve()) and not p.is_symlink()
        tar.add(p,arcname=p.relative_to(R).as_posix(),recursive=False)
digest=hashlib.sha256(archive.read_bytes()).hexdigest()
(R/'deployment-package.json').write_text(json.dumps(dict(sha256=digest,files=len(files),bytes=archive.stat().st_size),indent=2))
print(json.dumps(dict(sha256=digest,files=len(files),bytes=archive.stat().st_size)))
