from pathlib import Path
import tarfile,json,subprocess,sys
R=Path(__file__).resolve().parent
assert str(R)=='/data/share/lizh639/jz-live-validation-20261104'
assert not (R/'runtime-r7').exists()
with tarfile.open(R/'jz-runtime-r7.tar.gz') as tar:
    for member in tar.getmembers():assert member.isfile() and (R/member.name).resolve().is_relative_to(R/'runtime-r7')
    tar.extractall(R)
node='/data/share/lizh639/gui-seed-selection-20261030/environments/osworld/yz/.venv/bin/node'
lock=json.loads(subprocess.check_output([node,str(R/'runtime-r7/cli.mjs'),'lock'],text=True))
assert lock['sha256']==json.loads((R/'source-lock-r7.json').read_bytes())['sha256']
print(json.dumps({'runtime_r7_verified':lock['sha256'],'model_calls':0}))
