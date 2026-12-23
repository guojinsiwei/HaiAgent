"""Validate original task files, public starter manifests and executable modes."""
from pathlib import Path
import hashlib
import json
import sys
import tarfile

HERE = Path(__file__).resolve().parent
prior = json.loads((HERE/'prior-sha256.json').read_bytes())
commit = '2015f37b5c458f2562354de6b415e9182c91af64'
assert prior['commit'] == commit
root = HERE/'tasks'
archive = HERE / sys.argv[1]
prefix = 'longcli-bench-'+commit+'/tasks_long_cli/'
selected = set(prior['counts'])
seen = {}
with tarfile.open(archive,'r|gz') as tar:
    for m in tar:
        assert tar.pax_headers['comment'] == commit
        if m.name.startswith(prefix+'cmu15_445_p0/'):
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
        if rel in prior['files']:
            assert prior['files'][rel] == digest,rel
        target = root/rel
        target.parent.mkdir(exist_ok=True,parents=True)
        if target.exists():
            assert target.is_file() and not target.is_symlink() and target.read_bytes()==data,rel
        else:
            with target.open('xb') as stream:
                stream.write(data)
            target.chmod(0o755 if m.mode & 0o111 else 0o644)
        seen[rel] = digest
assert prior['files'].items() <= seen.items(), sorted(set(prior['files'])-set(seen))[:10]
for t in sorted(selected):
    for name in ('Dockerfile','task.yaml','run-tests.sh','tests/p2p.py','tests/f2p.py'):
        assert t+'/'+name in seen
    print(t, prior['counts'][t], 'prior hashes matched;', sum(path.startswith(t+'/') for path in seen), 'upstream files')
receipt = HERE/'source-sha256.json'
source_data = dict(commit=commit,prior_count=len(prior['files']),files=seen)
if receipt.exists():
    assert json.loads(receipt.read_bytes()) == source_data
else:
    receipt.write_text(json.dumps(source_data,indent=2))
