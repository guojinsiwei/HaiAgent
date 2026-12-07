"""Preserve final r4/r5 source-pinned worker evidence and the settled study budget."""
from pathlib import Path
import hashlib
import json
import sqlite3
import tarfile

root=Path(__file__).resolve().parent
revision='r5'
destination=root/f'budget-{revision}-snapshot.sqlite'
assert not destination.exists()
with sqlite3.connect('file:'+str(root/'budget.sqlite')+'?mode=ro',uri=True) as source, sqlite3.connect(destination) as target:
    source.backup(target)
names=['runtime-r4','runtime-r5','source-lock-r4.json','source-lock-r5.json',
       'registry-r4','registry-r5','background-work-r4','background-work-r5',
       'background-r4.json','background-r5.json','suite.json','task-model-config.json',
       'candidate-migration-r4.json','candidate-migration-r5.json','blocked-coverage-r5-result.json',
       'background-r4-cycle.stdout.log','background-r4-cycle.stderr.log',
       'background-r5-cycle.stdout.log','background-r5-cycle.stderr.log',
       'helper-snapshots','migrate_candidate_r4.py','validate_blocked_r4.py','collect_status.py',
       'budget-r5-snapshot.sqlite','live-status.json']
files=[]
for name in names:
    path=root/name
    assert path.exists(), name
    files.extend([p for p in path.rglob('*') if p.is_file() and '__pycache__' not in p.parts] if path.is_dir() else [path])
manifest={str(p.relative_to(root)):hashlib.sha256(p.read_bytes()).hexdigest() for p in files}
manifest_path=root/f'evidence-{revision}-manifest.json'
assert not manifest_path.exists()
manifest_path.write_text(json.dumps(manifest,indent=2)+'\n')
with tarfile.open(root/f'evidence-{revision}.tar.gz','x:gz') as archive:
    for p in files:
        archive.add(p,arcname=str(p.relative_to(root)),recursive=False)
    archive.add(manifest_path,arcname=manifest_path.name)
print(json.dumps({'files':len(files),'archive_bytes':(root/f'evidence-{revision}.tar.gz').stat().st_size}))
