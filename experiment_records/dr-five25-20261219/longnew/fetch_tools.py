"""Download the specific files selected by apt after verifying the signed index."""
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
import hashlib
import shlex
import subprocess
import urllib.parse

root = Path(__file__).resolve().parent / 'toolchain'
checks = dict(line.split() for line in (root/'checksums.txt').read_text().splitlines() if len(line.split()) == 2)
expected = {}
for line in (root/'requests.txt').read_text().splitlines():
    if not line.startswith("'https://deb.debian.org/debian/"):
        continue
    url, name, size, _ = shlex.split(line)
    path = urllib.parse.unquote(url.split('/debian/', 1)[1])
    assert path.startswith('pool/main/') and '..' not in path and name == Path(name).name
    expected[name] = url, int(size), checks[path]
assert expected

def download(name):
    url, size, sha = expected[name]
    target = root/'debs'/name
    def verified():
        return target.is_file() and target.stat().st_size == size and hashlib.sha256(target.read_bytes()).hexdigest() == sha
    if not verified():
        for u in [url, url.replace('deb.debian.org', 'mirrors.aliyun.com')]:
            proc = subprocess.run(['curl', '--connect-timeout', '9', '--max-time', '180', '-fsSL', u, '-o', str(target)])
            if proc.returncode == 0 and verified():
                break
    assert verified(), name
    print('ok',name,flush=True)

with ThreadPoolExecutor(8) as workers:
    list(workers.map(download, expected))
(root/'debs'/'SHA256SUMS').write_text(''.join(sha+'  '+name+'\n' for name, (_, _, sha) in sorted(expected.items())))
print('Verified', len(expected), 'packages')
