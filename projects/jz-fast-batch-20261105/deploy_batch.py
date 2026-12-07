"""Extract only into the explicitly authorized experiment root; never start API."""
from pathlib import Path
import tarfile,subprocess,json,os
R=Path('/data/share/lizh639/jz-live-validation-20261104');target=R/'fast-batch-20261105'
assert not target.exists(),'Fresh isolated deployment only'
with tarfile.open(R/'jz-fast-batch.tar.gz') as tar:
    for member in tar.getmembers():
        assert member.isfile() and (R/member.name).resolve().is_relative_to(target)
    tar.extractall(R)
B=Path('/data/share/lizh639/gui-seed-selection-20261030/environments/osworld/yz')
node=str(B/'.venv/bin/node');python=str(B/'.venv/bin/python')
lock=json.loads(subprocess.check_output([node,str(target/'runtime/cli.mjs'),'lock'],text=True))
assert lock['sha256']==json.loads((target/'source-lock.json').read_bytes())['sha256']
for script in target.glob('*.py'):compile(script.read_bytes(),str(script),'exec')
subprocess.run([python,str(target/'verify_batch_entry.py')],env=dict(os.environ,NODE=node),check=True)
print(json.dumps({'deployed':True,'source_sha256':lock['sha256'],'api_calls':0,'started':False}))
