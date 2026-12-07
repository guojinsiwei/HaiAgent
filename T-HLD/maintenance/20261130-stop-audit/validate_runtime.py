from pathlib import Path
import base64,json,subprocess
code=r'''
from pathlib import Path
import hashlib,json,subprocess
r=Path('/mnt/data3/surf3/t-hld-repair04-20261130/prerequisites')
p=r/'python-runtime.tar.gz';h=hashlib.sha256(p.read_bytes()).hexdigest()
assert h=='178d3d83b6e8e99285a65d3fce9c16b87952cc5efdb4d1a0e3ff3be18ff0fc9c'
cmd='mkdir -p /opt/kz-python && tar -xzf /tmp/python-runtime.tar.gz --strip-components=1 -C /opt/kz-python && /opt/kz-python/bin/python3 --version && /opt/kz-python/bin/python3 -c "import ssl,json;print(ssl.OPENSSL_VERSION)"'
out=subprocess.check_output(['docker','run','--rm','--network','none','--entrypoint','/bin/sh','--mount',f'type=bind,src={p},dst=/tmp/python-runtime.tar.gz,readonly','alexgshaw/qemu-alpine-ssh:20251031','-c',cmd],stderr=subprocess.STDOUT).decode()
receipt=dict(archive_sha256=h,source='Original HLD paired50 public Python archive',output=out,model_calls=0,task_solved=False)
(r/'PYTHON-VERIFIED.json').write_text(json.dumps(receipt,indent=2));print(json.dumps(receipt))
'''
cmd='python3 -c "import base64;exec(base64.b64decode(\''+base64.b64encode(code.encode()).decode()+'\'))"'
r=subprocess.run(['ssh','-T','surf3-new',cmd],capture_output=True,text=True,timeout=90)
if r.returncode:raise RuntimeError(r.stderr)
proof=json.loads(r.stdout);Path(__file__).with_name('PYTHON-VERIFIED.json').write_text(json.dumps(proof,indent=2));print(r.stdout)
