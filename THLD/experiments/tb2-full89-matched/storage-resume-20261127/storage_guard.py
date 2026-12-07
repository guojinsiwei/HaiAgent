"""Host output storage admission; no changes to task resources or model limits."""
import json,os,uuid
from pathlib import Path
MIN_FREE_BYTES=64*2**30
MIN_FREE_INODES=1000000

def capacity(root):
    s=os.statvfs(root)
    return dict(free_bytes=s.f_bavail*s.f_frsize,free_inodes=s.f_favail,device=os.stat(root).st_dev)

def healthy(value):
    return value['free_bytes']>=MIN_FREE_BYTES and value['free_inodes']>=MIN_FREE_INODES

def save(path,value):
    path=Path(path);temporary=path.with_name(path.name+'.'+uuid.uuid4().hex+'.tmp')
    try:
        with temporary.open('x') as stream:
            json.dump(value,stream,indent=2);stream.flush();os.fsync(stream.fileno())
        os.replace(temporary,path)
    finally:
        try:temporary.unlink(missing_ok=True)
        except OSError:pass

def checkpoint(path,value):
    # Progress I/O failure pauses new dispatch; it must not kill live workers.
    try:save(path,value);return True
    except OSError:return False
