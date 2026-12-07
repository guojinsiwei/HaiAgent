"""Create an isolated reviewed runtime, leaving running experiments untouched."""
from pathlib import Path
import hashlib
import json
import shutil
import subprocess
import zipfile

BASE = Path('/data/share/lizh639/jz-live-validation-20261104')
HERE = BASE / 'graph-review-20261106'
SOURCE = BASE / 'miniwob-restart-20261106'


def main():
    plan = json.loads((SOURCE / 'plan.json').read_bytes())
    stage = HERE / 'runtime'
    if stage.exists():
        raise RuntimeError('isolated stage already exists; inspect instead of replacing it')
    shutil.copytree(SOURCE / 'runtime', stage, ignore=shutil.ignore_patterns('__pycache__'))
    with zipfile.ZipFile(HERE / 'review-patch.zip') as archive:
        manifest = json.loads(archive.read('manifest.json'))
        for relative, expected in manifest['files'].items():
            p = Path(relative)
            if p.is_absolute() or '..' in p.parts:
                raise ValueError('unconfined patch path')
            data = archive.read(relative)
            if hashlib.sha256(data).hexdigest() != expected:
                raise ValueError('uploaded patch hash mismatch')
            target = stage / p
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(data)
    def lock(directory):
        return json.loads(subprocess.check_output([plan['node'], str(directory / 'cli.mjs'), 'lock'], text=True))
    old, new = lock(SOURCE / 'runtime'), lock(stage)
    before = {x['path']: x['sha256'] for x in old['files']}
    after = {x['path']: x['sha256'] for x in new['files']}
    changed = sorted(k for k in before.keys() | after.keys() if before.get(k) != after.get(k))
    if old['sha256'] != plan['runtime_sha256'] or not set(changed) <= set(manifest['files']):
        raise ValueError('source differs outside the reviewed patch')
    report = dict(old_sha256=old['sha256'], new_sha256=new['sha256'], changed=changed,
                  runtime=str(stage), active_runtime_unchanged=True, api_calls=0, gui_actions=0)
    (HERE / 'deployment.json').write_text(json.dumps(report, indent=2) + '\n')
    print(json.dumps(report))


if __name__ == '__main__':
    main()
