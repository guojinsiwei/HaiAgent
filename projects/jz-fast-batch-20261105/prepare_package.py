from pathlib import Path
import subprocess,json,tarfile,hashlib
R=Path(__file__).resolve().parent;JZ=R.parent/'JZ'
lock=json.loads(subprocess.check_output(['node',str(JZ/'cli.mjs'),'lock'],text=True,encoding='utf-8'))
(R/'source-lock.json').write_text(json.dumps(lock,indent=2)+'\n',encoding='utf-8')
prefix='fast-batch-20261105';archive=R/'jz-fast-batch.tar.gz'
with tarfile.open(archive,'w:gz') as tar:
    for row in lock['files']:tar.add(JZ/row['path'],arcname=prefix+'/runtime/'+row['path'])
    for asset in (JZ/'yz_source').rglob('*'):
        if asset.is_file() and asset.suffix not in ('.py','.mjs','.pyc') and not any(x in ('__pycache__','artifacts','.test-tmp','node_modules') for x in asset.relative_to(JZ).parts):
            tar.add(asset,arcname=prefix+'/runtime/'+asset.relative_to(JZ).as_posix())
    tar.add(JZ/'package.json',arcname=prefix+'/runtime/package.json')
    for name in ('run_batch.py','batch_recovery.py','start_batch.py','evaluate_batch.mjs','verify_batch_entry.py','manifest.json','low-effort-profile.json','source-lock.json'):
        tar.add(R/name,arcname=prefix+'/'+name)
    for path in (R/'task-specs').rglob('*.json'):tar.add(path,arcname=prefix+'/'+path.relative_to(R).as_posix())
print(json.dumps({'sha256':lock['sha256'],'archive_sha256':hashlib.sha256(archive.read_bytes()).hexdigest(),'files':len(lock['files'])}))
