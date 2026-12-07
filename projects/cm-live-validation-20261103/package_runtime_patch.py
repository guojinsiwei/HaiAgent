"""Package the final reviewed runtime separately from the first live attempt."""
from pathlib import Path
import hashlib,json,subprocess,tarfile

ROOT=Path(__file__).resolve().parent
CM=ROOT.parent/'yz-harness-evolution-v06-20261103'
lock=json.loads(subprocess.check_output(['node',str(CM/'cli.mjs'),'lock'],text=True,encoding='utf-8'))
with tarfile.open(ROOT/'runtime-r3.tar.gz','x:gz') as archive:
    for row in lock['files']:
        p=CM/row['path'];assert hashlib.sha256(p.read_bytes()).hexdigest()==row['sha256']
        archive.add(p,arcname='runtime-r3/'+row['path'])
    for name in ('package.json','README.md','EVALUATION.txt'):
        archive.add(CM/name,arcname='runtime-r3/'+name)
(ROOT/'source-lock-r3.json').write_text(json.dumps(lock,indent=2)+'\n',encoding='utf-8')
print(json.dumps({'runtime_sha256':lock['sha256'],'files':len(lock['files'])}))
