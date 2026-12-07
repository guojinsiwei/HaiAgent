"""Read only directory names and allowlisted experimental metadata."""
import datetime
import json
import os
from pathlib import Path
import re

roots=[Path.home().resolve()]
roots.extend(p for p in Path('/var/tmp').iterdir() if p.is_dir() and p.stat().st_uid==os.getuid())
skip={'.git','node_modules','.venv','venv','runtime','test-env','upstream','sources','official','offline-cache','offline-source','__pycache__','.cache','.npm'}
trials={}
metadata=[]
for root in roots:
    for parent,dirs,files in os.walk(root):
        dirs[:]=[d for d in dirs if d not in skip]
        p=Path(parent)
        if re.fullmatch(r'.+__[A-Za-z0-9]{5,12}',p.name):
            trials.setdefault(p.name.lower(),[]).append(str(p))
        for name in ('image-transport.jsonl','base-images.json','images.json','preparation.json'):
            if name not in files:continue
            f=p/name
            try:
                if f.stat().st_size>2_000_000:continue
                data=f.read_text()
                if name.endswith('.jsonl'):
                    records=[]
                    for line in data.splitlines():
                        try:
                            d=json.loads(line)
                            records.append({k:d[k] for k in ('original','mirror','image_id','digest') if k in d})
                        except ValueError:pass
                elif name=='images.json':
                    d=json.loads(data)
                    if not isinstance(d,list):continue
                    records=[{k:r[k] for k in ('image','id','digest','reused') if k in r} for r in d if isinstance(r,dict)]
                elif name=='preparation.json':
                    d=json.loads(data)
                    if not isinstance(d,dict):continue
                    records={k:d[k] for k in ('phase','images_ready','transport_refs','started','finished','updated') if k in d}
                else:
                    d=json.loads(data)
                    records=d
                metadata.append(dict(path=str(f),records=records))
            except (OSError,ValueError):pass
print(json.dumps(dict(time=datetime.datetime.now().astimezone().isoformat(),trials=trials,metadata=metadata)))
