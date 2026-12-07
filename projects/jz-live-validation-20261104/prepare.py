from pathlib import Path
import json,shutil,subprocess,tarfile
ROOT=Path(__file__).resolve().parent
BASE=ROOT.parent/'cm-main-workflow-clip-20261104'
JZ=ROOT.parent/'JZ'
lock=json.loads(subprocess.check_output(['node',str(BASE/'cli.mjs'),'lock'],text=True,encoding='utf-8'))
assert not JZ.exists()
for row in lock['files']:
    dst=JZ/row['path'];dst.parent.mkdir(parents=True,exist_ok=True);shutil.copyfile(BASE/row['path'],dst)
assets=list((BASE/'yz_source/vendor').glob('*/LICENSE'))
for asset in assets:
    dst=JZ/asset.relative_to(BASE);dst.parent.mkdir(parents=True,exist_ok=True);shutil.copyfile(asset,dst)
shutil.copytree(BASE/'config',JZ/'config')
for name in ('README.md','MECHANISM.txt','RESULT.txt'):shutil.copyfile(BASE/name,JZ/name)
package=json.loads((BASE/'package.json').read_bytes());package.update(name='jz',displayName='JZ workflow self-evolution')
(JZ/'package.json').write_text(json.dumps(package,indent=2)+'\n',encoding='utf-8')
p=JZ/'README.md';p.write_text('# JZ（0.9.1-dev）\n\nJZ 是用户于 2026-11-04 对主工作流自进化系统指定的正式名称。基于取消 CLIP 后的版本，保留测试发布门控。\n\n'+p.read_text(encoding='utf-8'),encoding='utf-8')
(ROOT/'authorization.json').write_text(json.dumps({'status':'approved','name':'JZ','budget_cny':10,'scope':'isolated real GUI tasks, task-end learning and mechanism verification','old_queues_authorized':False},indent=2)+'\n')
(ROOT/'source-lock.json').write_text(json.dumps(lock,indent=2)+'\n')
with tarfile.open(ROOT/'jz-runtime.tar.gz','w:gz') as tar:
    for row in lock['files']:tar.add(JZ/row['path'],arcname='runtime/'+row['path'])
    for asset in assets:tar.add(JZ/asset.relative_to(BASE),arcname='runtime/'+asset.relative_to(BASE).as_posix())
    tar.add(JZ/'package.json',arcname='runtime/package.json')
print(json.dumps({'name':'JZ','source_sha256':lock['sha256'],'files':len(lock['files'])}))
