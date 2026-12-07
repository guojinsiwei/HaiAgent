"""Deploy the frozen candidate into a fresh copy of the historical campaign."""
import hashlib
import io
import json
import shutil
import subprocess
import sys
import tarfile
from pathlib import Path

HOME = Path('/mnt/sdb/home/lizh639')
PARENT = HOME / 'tb2-hld-v7-paired-round-eight-2e239b61afd3-9741744785ec'
TREE = '7dbec88c91fe61575c36ee64539faeb898cf06efc1402b3d1d0216fe49fac400'
ROOT = HOME / ('tb2-hld-v7-count-evidence-eight-' + TREE[:12] + '-9741744785ec-runtime-lock1')
METHOD = 'HLD V7 count-evidence ' + TREE[:12]


def digest(file):
    with file.open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def read(file):
    return json.loads(file.read_text())


def write(file, data):
    file.write_text(json.dumps(data, indent=2) + '\n')


def prepare(bundle, resume_stage=False):
    assert read(PARENT / 'health.json')['state'] == 'finished'
    ready = read(PARENT / 'ready.json')
    assert ready['passed']
    for name, sha in ready['files'].items():
        assert digest(PARENT / name) == sha, name
    with tarfile.open(bundle, 'r:gz') as archive:
        lock = json.load(archive.extractfile('verification/source-lock.json'))
        assert lock['candidate'] == TREE
        assert hashlib.sha256(json.dumps(lock['files'], separators=(',', ':')).encode()).hexdigest() == TREE
        modules = {}
        for name, sha in lock['files'].items():
            assert Path(name).name == name and name.endswith('.mjs')
            data = archive.extractfile('src/' + name).read()
            assert hashlib.sha256(data).hexdigest() == sha
            modules[name] = data
    copied = set(ready['files']) - {'hld-new.tar.gz', 'algorithm-source-lock.json', 'protocol.json'}
    directories = ('dependencies', 'dependency-cache', 'image-cache', 'environment-locks')
    if resume_stage:
        assert all(not (ROOT / name).exists() for name in ('launch-once.marker', 'validation.json', 'admissions.json'))
        assert all(digest(ROOT / name) == ready['files'][name] for name in copied)
        assert all((ROOT / name).is_dir() for name in directories)
        assert (ROOT / 'venv').resolve() == (PARENT / 'venv').resolve()
    else:
        ROOT.mkdir()
        for name in sorted(copied):
            shutil.copy2(PARENT / name, ROOT / name)
        for name in directories:
            subprocess.run(['cp', '-a', '--reflink=auto', str(PARENT / name), str(ROOT / name)], check=True)
        (ROOT / 'venv').symlink_to((PARENT / 'venv').resolve(), target_is_directory=True)
    staged = ROOT / 'hld-new.staged.tar.gz'
    embedded_lock = 'kz/pilot-source-lock.json'
    algorithm = read(PARENT / 'algorithm-source-lock.json')
    entry = dict(algorithm['arms']['hld-new'], method=METHOD, sources=lock['files'])
    lock_written = False
    with tarfile.open(PARENT / 'hld-new.tar.gz', 'r|gz') as parent, \
            tarfile.open(str(staged), 'w|gz', compresslevel=3) as runtime:
        for member in parent:
            if member.name.startswith('hld-old/src/') and member.isfile():
                continue
            if member.name == embedded_lock:
                previous = json.load(parent.extractfile(member))
                assert not lock_written and previous['src'] == entry['src']
                assert previous['sources'] == algorithm['arms']['hld-new']['sources']
                data = json.dumps(dict(previous, method=METHOD, sources=lock['files']), indent=2).encode() + b'\n'
                member.size = len(data)
                runtime.addfile(member, io.BytesIO(data))
                lock_written = True
                continue
            runtime.addfile(member, parent.extractfile(member) if member.isfile() else None)
        for name, data in modules.items():
            member = tarfile.TarInfo('hld-old/src/' + name)
            member.size = len(data)
            member.mode = 0o644
            runtime.addfile(member, io.BytesIO(data))
    assert lock_written
    staged.replace(ROOT / 'hld-new.tar.gz')
    protocol = read(PARENT / 'protocol.json')
    protocol.update(arms=[METHOD], source_by_arm={'hld-new': METHOD},
                    candidate_source_tree=TREE, source_trees={'hld-new': TREE})
    write(ROOT / 'protocol.json', protocol)
    write(ROOT / 'algorithm-source-lock.json', dict(entry, arms={'hld-new': entry}))

    # Verify every shipped source from the rebuilt runtime, without executing it.
    found = {}
    checked_lock = None
    with tarfile.open(ROOT / 'hld-new.tar.gz', 'r|gz') as runtime:
        for member in runtime:
            if member.isfile() and member.name.startswith('hld-old/src/'):
                name = member.name.removeprefix('hld-old/src/')
                assert name not in found
                found[name] = hashlib.sha256(runtime.extractfile(member).read()).hexdigest()
            if member.name == embedded_lock:
                assert checked_lock is None
                checked_lock = json.load(runtime.extractfile(member))
    assert found == lock['files']
    assert all(checked_lock[name] == entry[name] for name in ('src', 'method', 'sources'))
    write(ROOT / 'ready.json', dict(passed=True, files={name: digest(ROOT / name) for name in ready['files']}))
    subprocess.run([str(ROOT / 'venv/bin/python'), str(ROOT / 'campaign.py')], cwd=ROOT, check=True)
    write(ROOT / 'validation.json', dict(passed=True, candidate=TREE, checked_modules=len(found),
        parent=PARENT.name, runtime_sha256=digest(ROOT / 'hld-new.tar.gz'),
        scope='Source, historical configuration and original campaign precheck. Per-task official preflights run before paid solving.'))
    print(ROOT, flush=True)


if __name__ == '__main__':
    prepare(Path(sys.argv[1]), resume_stage=sys.argv[2:] == ['--resume-stage'])
