"""Package the reviewed source and selected-arm launch helpers, excluding run data."""
from pathlib import Path
import hashlib,json,zipfile

ROOT=Path(__file__).resolve().parent
SOURCE=ROOT.parent/'JZ'
EXCLUDED={'node_modules','__pycache__','.test-tmp','artifacts','registry','.git'}
with zipfile.ZipFile(ROOT/'deployment.zip','w',zipfile.ZIP_DEFLATED) as archive:
    for file in sorted(SOURCE.rglob('*')):
        relative=file.relative_to(SOURCE)
        if file.is_file() and not any(p in EXCLUDED for p in relative.parts):
            archive.write(file,'runtime/'+relative.as_posix())
    for name in ('prepare_remote.py','stream_runner.py','resume_control.py','test_stream_runner.py'):
        archive.write(ROOT/name,name)
raw=(ROOT/'deployment.zip').read_bytes()
record={'sha256':hashlib.sha256(raw).hexdigest(),'bytes':len(raw)}
(ROOT/'package.json').write_text(json.dumps(record,indent=2)+'\n')
print(json.dumps(record))
