"""Extract a study evidence archive into a new directory and verify every recorded byte."""
from pathlib import Path, PurePosixPath
import argparse
import hashlib
import json
import tarfile

root = Path(__file__).resolve().parent
parser = argparse.ArgumentParser()
parser.add_argument('revision')
args = parser.parse_args()
assert args.revision.isalnum()
archive = root / f'evidence-{args.revision}.tar.gz'
manifest_path = root / f'evidence-{args.revision}-manifest.json'
out = root / f'evidence-{args.revision}'
assert not out.exists(), 'archive evidence already extracted; preserve original'
manifest = json.loads(manifest_path.read_bytes())
with tarfile.open(archive, 'r:gz') as tar:
    members = tar.getmembers()
    for member in members:
        name = PurePosixPath(member.name)
        assert not name.is_absolute() and '..' not in name.parts
        assert not member.issym() and not member.islnk()
        assert member.isfile() or member.isdir()
    tar.extractall(out, members=members, filter='data')
for name, expected in manifest.items():
    target = out.joinpath(*PurePosixPath(name).parts).resolve()
    assert target.is_relative_to(out.resolve())
    assert hashlib.sha256(target.read_bytes()).hexdigest() == expected, name
result = {'files_verified':len(manifest), 'revision':args.revision,
          'archive_sha256':hashlib.sha256(archive.read_bytes()).hexdigest(),
          'manifest_sha256':hashlib.sha256(manifest_path.read_bytes()).hexdigest()}
(root / f'evidence-{args.revision}-verification.json').write_text(json.dumps(result, indent=2)+'\n')
print(json.dumps(result))
