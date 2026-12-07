from pathlib import Path
import hashlib
import json
import shutil
import sys
import time
import zipfile

OLD = Path('/data/share/lizh639/zh-no-memory-batch-20261110')
ROOT = OLD.parent / 'zh-a-batch-restart-20261111'
assert not ROOT.exists(), 'Fresh run already exists'
ROOT.mkdir()
shutil.copytree(OLD / 'source', ROOT / 'source', ignore=shutil.ignore_patterns('__pycache__', '*.pyc'))
shutil.copytree(OLD / 'os_environment', ROOT / 'os_environment', symlinks=True,
                ignore=shutil.ignore_patterns('__pycache__', '*.pyc', 'assets'))
with zipfile.ZipFile('/tmp/zh-a-restart-20261111.zip') as archive:
    archive.extractall(ROOT)
for name in ('batch-r2.py', 'native_base.py'):
    p = ROOT / name
    text = p.read_text().replace(str(OLD), str(ROOT))
    text = text.replace("'zh-no-memory-batch-20261110/'", "'zh-a-batch-restart-20261111/'")
    p.write_text(text)
sys.path.insert(0, str(ROOT / 'source'))
from additive.config import validate_config
from additive.evolution import Registry

def save(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2))

for bench in ('osworld_verified', 'webarena_verified'):
    r = ROOT / bench
    r.mkdir()
    for name in ('source', 'os_environment'):
        (r / name).symlink_to(ROOT / name, target_is_directory=True)
    for name in ('tasks.json', 'plan.json', 'configs/without_memory.json'):
        (r / name).parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(OLD / bench / name, r / name)
    cfg = validate_config(json.loads((r / 'configs/without_memory.json').read_text()))
    registry = Registry(r / 'arms/without_memory/train/registry', cfg)
    save(r / 'initial-version.json', registry.current())

files = [p for p in (ROOT / 'source').rglob('*.py')]
files += [ROOT / 'batch-r2.py', ROOT / 'native_base.py']
save(ROOT / 'source-lock.json', {'files': {
    str(p.relative_to(ROOT)): hashlib.sha256(p.read_bytes()).hexdigest() for p in files
}})
save(ROOT / 'EXPERIMENT-IDENTITY.json', {
    'method_id': 'ZH_A', 'at': time.time(), 'prior_run': str(OLD),
    'fresh_restart_authorized': True, 'voluntary_abandonment': False,
    'old_accounting_retained': True, 'initial_graph': 'solver_seed',
    'task_order': 'original frozen order, commits in dispatch order',
    'training_boundary': 4, 'cross_task_memory': False,
})
print(ROOT)
