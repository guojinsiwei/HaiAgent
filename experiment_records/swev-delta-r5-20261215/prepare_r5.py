"""Prepare a single-arm SWE-Verified replay without modifying the paired run."""
import hashlib
import io
import json
import os
from pathlib import Path
import re
import shutil
import sys
import tarfile


ROOT = Path(__file__).resolve().parent
PARENT = Path('/mnt/data3/surf3/swev-delta-r43-20261215')
EXPERIMENT = '985bf778c8f7bfe40684dc8f2dcb7e15fc69ce5ff7079eef750c7ac69a90eb92'
DELTA = '5e342ae55aae10e97072474955bff3b8477b6f23769db232f3a8515978853bb6'


def digest(obj):
    return hashlib.sha256(json.dumps(obj, sort_keys=True, separators=(',', ':')).encode()).hexdigest()


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def read(path):
    return json.loads(path.read_bytes())


def modules(folder):
    files = {}
    for path in sorted(folder.glob('*.mjs')):
        if path.is_symlink() or not re.fullmatch('[a-zA-Z0-9._-]+', path.name):
            raise ValueError(path.name)
        files[path.name] = sha(path)
    return files


def manifest(folder):
    files = modules(folder)
    if not {'route-policy.mjs', 'plugin.mjs', 'policy.mjs'} <= files.keys():
        raise ValueError('missing candidate plugin or embedded exploration policy')
    return dict(parent=EXPERIMENT, name='R5', source=digest(files), files=files,
                online_learning='per_task_only', route_policy_sha256=files['route-policy.mjs'])


def pack(src):
    pin = manifest(src)
    target = ROOT / ('r5-' + pin['source'][:12] + '.tar.gz')
    with tarfile.open(target, 'w:gz') as arc:
        for name in pin['files']:
            arc.add(src / name, 'frozen_delta/' + name)
        for name in ('prepare_r5.py', 'compare.py'):
            arc.add(ROOT / name, name)
        content = json.dumps(pin, indent=2).encode()
        info = tarfile.TarInfo('r5.json')
        info.size = len(content)
        arc.addfile(info, io.BytesIO(content))
    print(target.name, 'bundle SHA256', sha(target), 'source', pin['source'], len(pin['files']))


def adapt(name, original, pin):
    """Fail closed if the paired launcher no longer matches its audited layout."""
    replacements = {
        'pair_solver.py': [(DELTA, pin['source']),
                           (",\n           'r43': 'b96aafad045c2c2ae5173e6f2e78eba7503620e9c24b4d0e3f51e58d292a3f64'", '')],
        'pair-loader.mjs': [(DELTA, pin['source']), ("!['delta','r43'].includes(arm)", "!frozen"),
                            ('frozen?44:56', 'frozen?%d:56' % len(pin['files']))],
        'pair_probe.py': [("for arm in ('delta','r43'):test(arm,image)", "test('delta',image)")],
        'run.py': [("ARMS=('delta','r43')", "ARMS=('delta',)"),
                   ('slots=8,api_slots=4', 'slots=4,api_slots=4'),
                   ('ThreadPoolExecutor(8)', 'ThreadPoolExecutor(4)'),
                   ('len(done)==24', 'len(done)==len(rows)'),
                   ("files=['env_pair.py'", "files=['r5.json','prepare_r5.py','pair_probe.py','env_pair.py'"),
                   ('online_learning=False,', "generation='R5',parent='" + EXPERIMENT + "',"
                    "online_learning='per_task_only',route_policy_sha256='" + pin['route_policy_sha256'] + "',")],
        'env_pair.py': [("RUNTIME = ROOT/'parser'", "RUNTIME = (ROOT/'parser').resolve(strict=True)")],
    }
    text = original
    for old, new in replacements[name]:
        if text.count(old) != 1:
            raise ValueError('unexpected parent layout ' + name + ' ' + old)
        text = text.replace(old, new)
    if name.endswith('.py'):
        compile(text, name, 'exec')
    return text


def prepare():
    if Path.cwd() != ROOT or ROOT.parent != PARENT.parent or ROOT == PARENT or (ROOT/'runs').exists():
        raise ValueError('expected a fresh sibling directory')
    pin = manifest(ROOT/'frozen_delta')
    if pin != read(ROOT/'r5.json') or set(pin['files']) != {p.name for p in (ROOT/'frozen_delta').iterdir()}:
        raise ValueError('candidate source mismatch')
    protocol = read(PARENT/'protocol.json')
    if protocol.pop('experiment') != EXPERIMENT or digest(protocol) != EXPERIMENT:
        raise ValueError('parent protocol mismatch')
    original = modules(PARENT/'frozen_delta')
    if digest(original) != DELTA or protocol['arms']['delta'] != DELTA or not original.keys() <= pin['files'].keys():
        raise ValueError('unexpected Delta baseline')
    changed = [n for n, h in original.items() if pin['files'][n] != h]
    print('changed', changed, 'added', sorted(pin['files'].keys() - original.keys()))
    for name, h in protocol['hashes'].items():
        if sha(PARENT/name) != h:
            raise ValueError('parent file changed ' + name)
    rows = protocol['jobs']
    if len(rows) != 12 or rows != read(PARENT/'environments.json'):
        raise ValueError('wrong cohort')
    for name in ['assets', 'parser', 'venv']:
        original_path = (PARENT/name).resolve(strict=True)
        if (ROOT/name).is_symlink():
            if (ROOT/name).resolve(strict=True) != original_path:
                raise ValueError('dependency mismatch: ' + name)
        else:
            (ROOT/name).symlink_to(original_path, target_is_directory=True)
    # Copy only the small runtime, not the historical audit, study or workspaces.
    runtime = PARENT/'delta2_evo'
    for part in ['src/*.mjs', 'profiles/*.json', 'evolution/*.mjs', 'infra/*.mjs',
                 'deployment/*.py', 'host/solver.mjs', 'deployment/worker.mjs',
                 'deployment/route.yml', 'datasets/*.py', 'package.json', 'run_job.py',
                 'verification/critic_fixture.py']:
        for file in runtime.glob(part):
            dest = ROOT/'delta2_evo'/file.relative_to(runtime)
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(file, dest)
    for name in ('env_pair.py', 'run.py', 'pair_solver.py', 'pair-loader.mjs', 'pair_probe.py'):
        (ROOT/name).write_text(adapt(name, (PARENT/name).read_text(), pin))
    for name in ('work.py', 'metrics.py', 'pair-check.mjs', 'selection.json', 'hashes.json', 'environments.json'):
        shutil.copyfile(PARENT/name, ROOT/name)
    for row in rows:
        for sub, filename in [('baseline','official.json'), ('baseline','ok.json'), ('prep','ok.json')]:
            folder = Path(sub)/row['task']
            (ROOT/folder).mkdir(parents=True, exist_ok=True)
            shutil.copyfile(PARENT/folder/filename, ROOT/folder/filename)
    print('R5_PREPARED', pin['source'], len(pin['files']), 'modules,', len(rows), 'tasks')


if __name__ == '__main__':
    os.umask(0o077)
    if len(sys.argv) == 3 and sys.argv[1] == 'pack':
        pack(Path(sys.argv[2]).resolve(strict=True))
    elif sys.argv[1:] == ['prepare']:
        prepare()
    else:
        raise SystemExit('prepare_r5.py pack SRC | prepare')
