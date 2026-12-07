"""Read-only inventory of saved LongCLI Docker/rootfs tar archives."""
import json
import os
from pathlib import Path

assert os.getuid()==1016 and os.uname().nodename=='BC-Server01'
roots=[]
for parent in (Path('/var/tmp'),Path('/mnt/sdb/home/lizh639')):
    roots.extend(p for p in parent.iterdir() if p.is_dir() and 'longcli' in p.name.lower() and p.stat().st_uid==1016)
found=[]
for root in roots:
    for dirname,dirs,files in os.walk(root,followlinks=False):
        depth=len(Path(dirname).relative_to(root).parts)
        dirs[:]=[d for d in dirs if depth<3 and d not in ('upstream','sources','node_modules','.git','.venv')]
        for name in files:
            if name.endswith(('.tar','.tar.gz','.tar.zst','.oci')):
                p=Path(dirname)/name
                try:
                    found.append(dict(path=str(p),bytes=p.stat().st_size))
                except OSError:
                    pass
print(json.dumps(dict(roots=len(roots),archives=found),ensure_ascii=False))
