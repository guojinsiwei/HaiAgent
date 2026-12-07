from pathlib import Path
import subprocess,json,tarfile
R=Path(__file__).resolve().parent;JZ=R.parent/'JZ'
lock=json.loads(subprocess.check_output(['node',str(JZ/'cli.mjs'),'lock'],text=True,encoding='utf-8'))
(R/'source-lock-r7.json').write_text(json.dumps(lock,indent=2)+'\n')
with tarfile.open(R/'jz-runtime-r7.tar.gz','w:gz') as tar:
    for row in lock['files']:tar.add(JZ/row['path'],arcname='runtime-r7/'+row['path'])
    for asset in (JZ/'yz_source').rglob('*'):
        if asset.is_file() and asset.suffix not in ('.py','.mjs','.pyc') and not any(x in ('__pycache__','artifacts','.test-tmp','node_modules') for x in asset.relative_to(JZ).parts):
            tar.add(asset,arcname='runtime-r7/'+asset.relative_to(JZ).as_posix())
    tar.add(JZ/'package.json',arcname='runtime-r7/package.json')
print(json.dumps({'sha256':lock['sha256'],'files':len(lock['files'])}))
