"""Read-only check of the LongCLI task directory and saved rootfs archives."""
import json
from pathlib import Path

root=Path('/var/tmp/lizh639-longcli-v6-raw-paired10-20261001')
names=['base-images.json','protocol.json','make-pytest-rootfs.tar','c-env-rootfs.tar']
result=[]
for name in names:
    p=root/name
    if p.exists():
        s=p.stat()
        result.append(dict(name=name,exists=True,bytes=s.st_size,owner_uid=s.st_uid))
    else:
        result.append(dict(name=name,exists=False))
print(json.dumps(dict(root=str(root),files=result)))
