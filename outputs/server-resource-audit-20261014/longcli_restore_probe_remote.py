"""Read-only inventory for possible LongCLI Docker image restoration."""
import json
import os
from pathlib import Path

assert os.getuid()==1016 and os.uname().nodename=='BC-Server01'
roots=[]
for parent in (Path('/var/tmp'),Path('/mnt/sdb/home/lizh639')):
    for p in parent.iterdir():
        if p.is_dir() and 'longcli' in p.name.lower() and p.stat().st_uid==1016:
            roots.append(p)
rows=[]
for root in roots:
    top=[]
    for p in root.iterdir():
        if p.is_file() and (p.suffix=='.tar' or p.name in ('base-images.json','protocol.json','input-manifest.json','college_prepare.py')):
            top.append(dict(name=p.name,bytes=p.stat().st_size))
    upstream=root/'upstream'
    src=root/'upstream/longcli_dockerImage'
    taskdir=root/'upstream/tasks_long_cli'
    rows.append(dict(path=str(root),top_files=top,upstream=upstream.is_dir(),
                     base_source=src.is_dir(),task_source_count=len(list(taskdir.iterdir())) if taskdir.is_dir() else 0,
                     base_dockerfiles=[p.name for p in src.glob('Dockerfile.*-base')] if src.is_dir() else []))
st=os.statvfs('/')
print(json.dumps(dict(roots=rows,root_available_bytes=st.f_bavail*st.f_frsize),ensure_ascii=False))
