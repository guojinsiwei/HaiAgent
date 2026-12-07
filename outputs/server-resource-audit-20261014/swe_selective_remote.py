"""Read-only targeted provenance scan of personal experiment metadata."""
import json
import os
from pathlib import Path
import time

assert os.getuid() == 1016 and os.uname().nodename == 'BC-Server01'
start=time.monotonic()
tmp=Path('/var/tmp')
roots=[p for p in tmp.iterdir() if p.is_dir() and p.stat().st_uid==1016]
roots.append(Path('/mnt/sdb/home/lizh639'))
suffixes={'.py','.sh','.json','.jsonl','.md','.txt','.yaml','.yml','.toml','.csv','.log','.ini','.cfg'}
skip={'.git','.cache','.npm','node_modules','.venv','venv','__pycache__','offline-cache',
      'offline-source','sources','upstream','datasets','data','site-packages',
      'target','build','dist','trial-workspaces','runtime','test-env','official'}
hits=[]
scanned=0
visited=[]
for root in roots:
    visited.append(str(root))
    for dirname,dirs,files in os.walk(root,followlinks=False):
        depth=len(Path(dirname).relative_to(root).parts)
        dirs[:]=[d for d in dirs if d not in skip and not d.startswith('.') and depth<4]
        for name in files:
            p=Path(dirname)/name
            if p.suffix.lower() not in suffixes:
                continue
            try:
                st=p.stat()
                if st.st_size==0 or st.st_size>2*2**20 or not p.is_file():
                    continue
                scanned+=1
                data=p.read_bytes().lower()
            except (PermissionError,OSError):
                continue
            if b'swerebenchv2' in data or b'swe-rebench' in data or b'swerebench' in data:
                hits.append(str(p))
print(json.dumps(dict(roots=len(roots),visited=len(visited),scanned=scanned,
                      elapsed_sec=round(time.monotonic()-start,2),hits=hits[:100],
                      total_hits=len(hits))))
