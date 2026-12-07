"""Archive the reviewed r4 runtime without replacing earlier live evidence."""
from pathlib import Path
import argparse
import hashlib
import json
import subprocess
import tarfile

root = Path(__file__).resolve().parent
parser = argparse.ArgumentParser()
parser.add_argument('--revision', default='r4')
revision = parser.parse_args().revision
assert revision.isalnum()
cm = root.parent / 'yz-harness-evolution-v06-20261103'
lock = json.loads(subprocess.check_output(['node', str(cm/'cli.mjs'), 'lock'], text=True, encoding='utf-8'))
with tarfile.open(root/f'runtime-{revision}.tar.gz', 'x:gz') as archive:
    for row in lock['files']:
        source = cm/row['path']
        assert hashlib.sha256(source.read_bytes()).hexdigest() == row['sha256']
        archive.add(source, arcname=f'runtime-{revision}/'+row['path'])
    for name in ('README.md', 'package.json', 'EVALUATION.txt', 'yz_source/vendor/agent_eval_refine/LICENSE'):
        archive.add(cm/name, arcname=f'runtime-{revision}/'+name)
(root/f'source-lock-{revision}.json').write_text(json.dumps(lock, indent=2)+'\n', encoding='utf-8')
print(json.dumps({'runtime_sha256':lock['sha256'], 'source_files':len(lock['files'])}))
