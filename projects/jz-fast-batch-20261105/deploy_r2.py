from pathlib import Path
import tarfile,json,subprocess,os
R=Path(__file__).resolve().parent;B=Path('/data/share/lizh639/gui-seed-selection-20261030/environments/osworld/yz')
assert str(R)=='/data/share/lizh639/jz-live-validation-20261104/fast-batch-20261105'
old=json.loads((R/'launch.json').read_bytes())
try:os.kill(old['pid'],0)
except ProcessLookupError:pass
else:raise RuntimeError('Prior process alive')
assert not (R/'runtime-r2').exists()
with tarfile.open(R/'jz-runtime-r2.tar.gz') as tar:
    for member in tar.getmembers():assert member.isfile() and (R/member.name).resolve().is_relative_to(R/'runtime-r2')
    tar.extractall(R)
lock=json.loads(subprocess.check_output([str(B/'.venv/bin/node'),str(R/'runtime-r2/cli.mjs'),'lock'],text=True))
assert lock['sha256']==json.loads((R/'source-lock-r2.json').read_bytes())['sha256']
print(json.dumps({'deployed':True,'runtime_sha256':lock['sha256'],'api_calls':0}))
