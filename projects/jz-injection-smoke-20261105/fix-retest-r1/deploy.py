"""Install the reviewed patch in a new isolated runtime; no model calls."""
from pathlib import Path
import base64, io, json, shutil, subprocess, zipfile

root = Path('/data/share/lizh639/jz-live-validation-20261104/injection-model-probe-20261105')
origin = root.parent / 'fast-batch-20261105/runtime-r2'
target = root / 'runtime-fix-r1'
node = '/data/share/lizh639/gui-seed-selection-20261030/environments/osworld/yz/.venv/bin/node'
def lock(directory):
    return json.loads(subprocess.check_output([node, str(directory/'cli.mjs'), 'lock'], text=True))['sha256']

assert lock(origin) == 'b4e2b8a2348b98fdd19f577a574ed5dcf0a2b1b00b976082f598c26d32820572'
assert not target.exists()
bundle = zipfile.ZipFile(io.BytesIO(base64.b64decode((root/'fix-r1-patch.b64').read_bytes())))
for name in bundle.namelist():
    assert not Path(name).is_absolute() and '..' not in Path(name).parts
shutil.copytree(origin, target)
bundle.extractall(target)
actual = lock(target)
assert actual == 'b40bf068ac96241ac7f2b4cbcbd2b93f5697e95e20627364de72bce9aa240ce5', actual
print(json.dumps({'status':'deployed', 'runtime_sha256':actual}))
