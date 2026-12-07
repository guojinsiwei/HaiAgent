"""Read-only search for the exact SWE-Rebench image family in this user's files."""
import datetime
import json
import os
from pathlib import Path
import time

assert os.getuid() == 1016 and os.uname().nodename == 'BC-Server01'
start = time.monotonic()
skip = {'.git','.cache','.npm','node_modules','.venv','venv','__pycache__',
        'offline-cache','offline-source','sources','upstream','datasets','data',
        'site-packages','python3.12','python3.11','target','build','dist',
        'trial-workspaces','runtime','test-env','official'}
suffixes = {'.py','.sh','.json','.jsonl','.md','.txt','.yaml','.yml','.toml','.csv','.log','.ini','.cfg'}
needles = (b'swerebenchv2',b'swe-rebench',b'swerebench')
roots = []
try:
    roots.extend(p for p in Path('/var/tmp').iterdir()
                 if p.is_dir() and p.stat().st_uid == 1016)
except PermissionError:
    pass
roots.append(Path('/mnt/sdb/home/lizh639'))
hits = []
filenames = []
scanned = 0
stopped = False
visited_roots = []
for root in roots:
    if time.monotonic()-start > 100 or scanned >= 50000:
        stopped = True
        break
    visited_roots.append(str(root))
    for dirname, dirs, files in os.walk(root, followlinks=False):
        if time.monotonic()-start > 100 or scanned >= 50000:
            stopped = True
            break
        dirs[:] = [d for d in dirs if d not in skip and not d.startswith('.')]
        for name in files:
            if time.monotonic()-start > 100 or scanned >= 50000:
                stopped = True
                break
            path = Path(dirname)/name
            if 'swerebench' in name.lower() or 'swe-rebench' in name.lower():
                filenames.append(str(path))
            if path.suffix.lower() not in suffixes:
                continue
            try:
                st = path.stat()
                if st.st_size > 2*2**20 or st.st_size == 0 or not path.is_file():
                    continue
                scanned += 1
                content = path.read_bytes().lower()
            except (PermissionError, OSError):
                continue
            found = [n.decode() for n in needles if n in content]
            if found:
                hits.append(dict(path=str(path), patterns=found, owner_uid=st.st_uid,
                                 modified=datetime.datetime.fromtimestamp(st.st_mtime).isoformat(),
                                 bytes=st.st_size))
print(json.dumps(dict(scanned=scanned, roots=len(roots), elapsed_sec=round(time.monotonic()-start,2),
                      stopped=stopped, visited_roots=visited_roots,
                      matching_filenames=filenames[:100],
                      hits=hits[:100], total_hits=len(hits)), ensure_ascii=False))
