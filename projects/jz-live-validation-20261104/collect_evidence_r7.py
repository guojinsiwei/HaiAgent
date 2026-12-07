"""Read-only evidence archive and consistent SQLite backup; no model calls."""
from pathlib import Path
import json,sqlite3,tarfile,hashlib
R=Path(__file__).resolve().parent;stage=R/'evidence-r7';stage.mkdir(exist_ok=True)
with sqlite3.connect('file:'+str(R/'budget.sqlite')+'?mode=ro',uri=True) as src:
    with sqlite3.connect(stage/'budget-snapshot.sqlite') as dst:src.backup(dst)
roots=['workflow-efficiency-r7','workflow-evaluation-r7/worker','registry-r7','inheritance-new-task-r7',
       'r7-progress.json','publication-diagnostic-r7.json','source-lock-r7.json','migration-r7.json',
       'workflow-evaluation-r7/suite.json','workflow-evaluation-r7/ASSERTIONS.txt',
       'evaluation-r7.stdout.log','evaluation-r7.stderr.log','efficiency-repair-r7.stdout.log','efficiency-repair-r7.stderr.log']
skip={'__pycache__','cache','task-cache','node_modules','.git'}
files=[stage/'budget-snapshot.sqlite']
for name in roots:
    p=R/name
    if not p.exists():continue
    files.extend([q for q in p.rglob('*') if q.is_file() and not q.is_symlink() and not set(q.relative_to(p).parts)&skip] if p.is_dir() else [p])
files=sorted(set(files))
manifest=[dict(path=str(p.relative_to(R)),sha256=hashlib.sha256(p.read_bytes()).hexdigest(),bytes=p.stat().st_size) for p in files]
(stage/'manifest.json').write_text(json.dumps(manifest,indent=2))
with tarfile.open(R/'evidence-r7.tar.gz','w:gz') as tar:
    for p in files+[stage/'manifest.json']:tar.add(p,arcname=p.relative_to(R),recursive=False)
print(json.dumps({'files':len(files),'archive_bytes':(R/'evidence-r7.tar.gz').stat().st_size,'model_calls':0}))
