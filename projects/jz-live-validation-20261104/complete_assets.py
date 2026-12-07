from pathlib import Path
import shutil
R=Path(__file__).resolve().parent
source=R.parent/'cm-main-workflow-clip-20261104/yz_source'
target=R.parent/'JZ/yz_source'
count=0
for p in source.rglob('*'):
    if not p.is_file() or p.suffix in ('.py','.mjs','.pyc') or any(x in ('__pycache__','artifacts','.test-tmp','node_modules') for x in p.relative_to(source).parts):continue
    dst=target/p.relative_to(source);dst.parent.mkdir(parents=True,exist_ok=True);shutil.copyfile(p,dst);count+=1
print('Runtime data assets copied:',count)
