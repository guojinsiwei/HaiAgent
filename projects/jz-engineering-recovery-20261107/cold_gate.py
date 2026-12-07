"""One CPU/disk-heavy cold start at a time across both benchmarks."""
from contextlib import contextmanager
import fcntl
import json
import os
from pathlib import Path
import time

GATE=Path('/data/share/lizh639/jz-live-validation-20261104/shared-cold-start-20261107')

@contextmanager
def cold_start(waiting=None,stopped=lambda:False):
    GATE.mkdir(exist_ok=True)
    with (GATE/'cold.lock').open('a') as lock:
        while True:
            if stopped():raise RuntimeError('user_stop')
            try:fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB);break
            except BlockingIOError:
                if waiting:waiting(True)
                time.sleep(2)
        (GATE/'owner.json').write_text(json.dumps({'pid':os.getpid(),'at':time.time()}))
        try:
            if waiting:waiting(False)
            yield
        finally:fcntl.flock(lock,fcntl.LOCK_UN)
