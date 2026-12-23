"""Validate original task files, public starter manifests and executable modes."""
from pathlib import Path
import hashlib
import json
import tarfile

HERE = Path(__file__).resolve().parent
selected = {'61810_syscall','61810_traps','cmu15_445_p0','cmu15_445_p1','cmu15_445_p2'}
commit = '2015f37b5c458f2562354de6b415e9182c91af64'

root = HERE/'tasks'
archive = HERE.parents[1]/'dr-five25-20261219/longnew/official-complete.tgz'
prefix = 'longcli-bench-'+commit+'/tasks_long_cli/'
seen = {}
with tarfile.open(archive,'r|gz') as tar:
    for m in tar:
        assert tar.pax_headers['comment'] == commit
        if m.name.startswith(prefix+'cmu15_445_p3/'):
            break
        if not m.name.startswith(prefix) or m.isdir():
            continue
        rel = m.name.removeprefix(prefix)
        if rel.split('/')[0] not in selected:
            continue
        assert m.isfile() and not Path(rel).is_absolute() and '..' not in Path(rel).parts
        assert rel not in seen
        data = tar.extractfile(m).read()
        assert len(data) == m.size
        digest = hashlib.sha256(data).hexdigest()
        target = root/rel
        target.parent.mkdir(exist_ok=True,parents=True)
        if target.exists():
            assert target.is_file() and not target.is_symlink() and target.read_bytes()==data,rel
        else:
            with target.open('xb') as stream:
                stream.write(data)
            target.chmod(0o755 if m.mode & 0o111 else 0o644)
        seen[rel] = digest
for t in sorted(selected):
    for name in ('Dockerfile','task.yaml','run-tests.sh','tests/p2p.py','tests/f2p.py'):
        assert t+'/'+name in seen
    print(t, sum(path.startswith(t+'/') for path in seen), 'upstream files')
receipt = HERE/'source-sha256-v2.json'
source_data = dict(commit=commit,files=seen)
if receipt.exists():
    assert json.loads(receipt.read_bytes()) == source_data
else:
    receipt.write_text(json.dumps(source_data,indent=2))
