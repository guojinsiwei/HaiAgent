from pathlib import Path
import base64
import io
import subprocess
import zipfile

ROOT = Path(__file__).resolve().parent
PROJECT = ROOT.parents[1]
PREVIOUS = ROOT.parent / 'v010-loop6-cap400-20261201'
files = {
    'deploy.py': (ROOT / 'deploy.py').read_bytes(),
    'entry.mjs': (ROOT / 'entry.mjs').read_bytes(),
    'worker.py': (PREVIOUS / 'worker.py').read_bytes(),
    'coordinator.py': (PREVIOUS / 'coordinator.py').read_bytes(),
    'agents.py': (PREVIOUS / 'agents.py').read_bytes().replace(b'THLD_v2-0.1.0', b'THLD_v2-0.1.2'),
    'thld-v2-0.1.2.tgz': (PROJECT / 'thld-v2-0.1.2.tgz').read_bytes(),
}
payload = io.BytesIO()
with zipfile.ZipFile(payload, 'w', compression=zipfile.ZIP_DEFLATED) as archive:
    for name, data in files.items(): archive.writestr(name, data)
remote = r'''
from pathlib import Path
import io,subprocess,sys,zipfile
root=Path('/mnt/data3/surf3/thld-v2-v012-loop6-cap400-20261201')
root.mkdir()
with zipfile.ZipFile(io.BytesIO(sys.stdin.buffer.read())) as archive:
    expected={'deploy.py','entry.mjs','agents.py','worker.py','coordinator.py','thld-v2-0.1.2.tgz'}
    assert set(archive.namelist())==expected;archive.extractall(root)
result=subprocess.run(['python3',str(root/'deploy.py')],cwd=root)
raise SystemExit(result.returncode)
'''
command = "python3 -c \"import base64;exec(base64.b64decode('" + base64.b64encode(remote.encode()).decode() + "'))\""
result = subprocess.run(['ssh', '-T', '-o', 'BatchMode=yes', 'surf3-new', command], input=payload.getvalue(), capture_output=True, timeout=300)
print(result.stdout.decode(errors='replace'));print(result.stderr.decode(errors='replace')[-3000:]);raise SystemExit(result.returncode)
