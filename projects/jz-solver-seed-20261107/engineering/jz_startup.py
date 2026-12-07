"""Application-owned cold-reset admission, outside native reset's timer."""
from contextlib import asynccontextmanager
import asyncio
import fcntl
import os
import json
import sys
from pathlib import Path
import time

SLOTS = Path('/tmp/jz-cua-reset-v2')
STOP = Path('/data/share/lizh639/jz-live-validation-20261104/lite-osworld-solver-glm-20261107/USER-STOP.json')


def queue_marker(waiting):
    if '--job' not in sys.argv:
        return
    path = Path(sys.argv[sys.argv.index('--job') + 1]).parent / 'admission-wait.json'
    # The outer episode admission creates this record before native reset.
    if not path.exists():
        return
    value = json.loads(path.read_text())
    value.update(waiting=waiting, at=time.time(), reason='native cold-reset queue before reset timer')
    temp = path.with_name(path.name + '.cold-' + str(os.getpid()) + '.tmp')
    temp.write_text(json.dumps(value))
    temp.replace(path)


def is_osworld(env):
    seen = set()
    for _ in range(16):
        if id(env) in seen:
            break
        seen.add(id(env))
        if type(env).__module__.startswith('lite.gym.envs.lite.osworld'):
            return True
        env = getattr(env, 'env', None)
        if env is None:
            break
    return False


@asynccontextmanager
async def reset_admission(env):
    if not is_osworld(env):
        yield
        return
    SLOTS.mkdir(parents=True, exist_ok=True)
    held = None
    deadline = time.monotonic() + 1800
    try:
        queue_marker(True)
        while held is None:
            if STOP.exists():
                raise RuntimeError('user_stop')
            if time.monotonic() >= deadline:
                raise TimeoutError('cold-reset admission exceeded 1800s before native reset')
            for i in range(3):
                f = (SLOTS / ('slot-%d.lock' % i)).open('a')
                try:
                    fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
                except BlockingIOError:
                    f.close()
                    continue
                held = f
                break
            if held is None:
                await asyncio.sleep(.2)
        queue_marker(False)
        yield
    finally:
        queue_marker(False)
        if held is not None:
            held.close()
