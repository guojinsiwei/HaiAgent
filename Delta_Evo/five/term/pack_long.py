"""Bundle only the six selected LongCLI source trees from the frozen 2026-10 trial."""
import hashlib
import json
import sys
import tarfile
from pathlib import Path

ROOT=Path(__file__).resolve().parents[3]/'experiment_records/longcli-v6-raw-paired10-20261001'
SELECT=('cs61_fa24_hog','cs61_fa24_hw08','cs61_fa24_ants','cs61_fa24_cats','cs61_fa24_scheme','ap1400_2_hw35')
CORE=('harness/harness.py','parsers/base_parser.py','parsers/pytest_parser.py')

def package(dest):
    m=json.loads((ROOT/'input-manifest.json').read_bytes())
    assert m['commit']=='2015f37b5c458f2562354de6b415e9182c91af64'
    with tarfile.open(dest,'x:gz',compresslevel=2) as out:
        for name,sha in m['files'].items():
            if name not in ['upstream/terminal_bench/'+x for x in CORE] and not any(
                    name.startswith('upstream/tasks_long_cli/'+t+'/') for t in SELECT):
                continue
            file=ROOT/name
            if file.is_symlink() or hashlib.sha256(file.read_bytes()).hexdigest()!=sha:
                raise ValueError(name)
            out.add(file,arcname=name,recursive=False)
        out.add(ROOT/'input-manifest.json',arcname='input-manifest.json')
    print('LongCLI source sha256',hashlib.sha256(Path(dest).read_bytes()).hexdigest())

if __name__=='__main__':package(sys.argv[1])
