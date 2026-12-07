"""Package the reviewed source into an isolated deployment, excluding run data."""
from pathlib import Path
import hashlib,json,zipfile
ROOT=Path(__file__).resolve().parent
SOURCE=ROOT.parent/'JZ'
EXCLUDED={'node_modules','__pycache__','.test-tmp','artifacts','registry','.git'}
with zipfile.ZipFile(ROOT/'deployment.zip','w',zipfile.ZIP_DEFLATED) as archive:
    for file in sorted(SOURCE.rglob('*')):
        relative=file.relative_to(SOURCE)
        if not file.is_file() or any(p in EXCLUDED for p in relative.parts):continue
        archive.write(file,'runtime/'+relative.as_posix())
    archive.write(ROOT/'prepare_remote.py','prepare_remote.py')
raw=(ROOT/'deployment.zip').read_bytes()
record={'sha256':hashlib.sha256(raw).hexdigest(),'bytes':len(raw)}
(ROOT/'package.json').write_text(json.dumps(record,indent=2)+'\n')
print(json.dumps(record))
