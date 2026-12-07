"""Check personal shell histories for the exact SWE-Rebench image family."""
import json
from pathlib import Path

home=Path('/mnt/sdb/home/lizh639')
result=[]
for name in ('.bash_history','.zsh_history','.python_history'):
    p=home/name
    if not p.exists() or p.stat().st_size > 10*2**20:
        continue
    data=p.read_bytes().lower()
    result.append(dict(path=str(p),size=p.stat().st_size,
                       swerebenchv2=data.count(b'swerebenchv2'),
                       swe_rebench=data.count(b'swe-rebench'),
                       swerebench=data.count(b'swerebench')))
print(json.dumps(result))
