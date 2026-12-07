"""Application-owned cold-reset admission, outside native reset's timer."""
from contextlib import asynccontextmanager
import asyncio
import fcntl
import os
import json
import sys
from pathlib import Path
import time

SLOTS = Path('/data/share/lizh639/jz-live-validation-20261104/os-independent-cold-start-20261108')
SETTINGS = SLOTS / 'settings.json'


def io_pressure_high():
    # Read-only host pressure; queue outside native reset's timer.
    try:
        line=next(x for x in Path("/proc/pressure/io").read_text().splitlines() if x.startswith("full "))
        values=dict(x.split("=",1) for x in line.split()[1:])
        return float(values["avg10"]) >= 35.0
    except (OSError,ValueError,KeyError,StopIteration):
        return False

def cold_limit():
    value = json.loads(SETTINGS.read_text())['max_starting']
    if not isinstance(value, int) or not 1 <= value <= 6:
        raise ValueError('cold-start limit must be 1..6')
    return value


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
    import uuid
    if str(STOP.parent) not in sys.path:
        sys.path.insert(0,str(STOP.parent))
    from priority_admission import effective_counts
    from zh_dispatch_policy import metadata,select_ticket,granted
    queue=SLOTS/'queue'
    queue.mkdir(parents=True,exist_ok=True)
    name=str(time.time_ns()).zfill(22)+'-'+uuid.uuid4().hex
    ticket=queue/name
    hidden=queue/('.'+name)
    owner=hidden.open('x+')
    fcntl.flock(owner,fcntl.LOCK_EX)
    case=Path(sys.argv[sys.argv.index('--job')+1]).parent if '--job' in sys.argv else SLOTS/'unknown'
    info=dict(at=time.time(),name=name,pid=os.getpid(),**metadata(case))
    owner.write(json.dumps(info));owner.flush();hidden.replace(ticket)
    held=None
    deadline=time.monotonic()+1800
    def read_json(path):
        try:return json.loads(path.read_text())
        except (OSError,ValueError):return {}
    def save_json(path,value):
        temp=path.with_name(path.name+'.'+str(os.getpid())+'.tmp')
        temp.write_text(json.dumps(value));temp.replace(path)
    try:
        queue_marker(True)
        while held is None:
            if STOP.exists():
                raise RuntimeError('user_stop')
            if time.monotonic()>=deadline:
                raise TimeoutError('cold-reset admission exceeded1800s before native reset')
            if io_pressure_high():
                await asyncio.sleep(2)
                continue
            with (SLOTS/'dispatch.lock').open('a') as dispatch_lock:
                fcntl.flock(dispatch_lock,fcntl.LOCK_EX)
                live=[]
                for peer in sorted(p for p in queue.iterdir() if not p.name.startswith('.')):
                    if peer!=ticket:
                        try:
                            with peer.open() as f:
                                try:fcntl.flock(f,fcntl.LOCK_EX|fcntl.LOCK_NB)
                                except BlockingIOError:pass
                                else:peer.unlink(missing_ok=True);continue
                        except FileNotFoundError:continue
                    try:value=read_json(peer);stamp=peer.stat().st_mtime
                    except FileNotFoundError:continue
                    live.append(dict(name=peer.name,at=value.get('at',stamp),group=value.get('group','legacy'),stage=value.get('stage','unknown'),policy_version=value.get('policy_version')))
                state=read_json(SLOTS/'fair-dispatch.json')
                now=time.time();changed=False
                if now-state.get('counts_at',0)>15:
                    state.update(counts=effective_counts(STOP.parent),counts_at=now)
                    changed=True
                selected,mode=select_ticket(live,state.get('counts',{}),state,now)
                if selected==name:
                    for i in range(cold_limit()):
                        f=(SLOTS/('cold-%d.lock'%i)).open('a')
                        try:fcntl.flock(f,fcntl.LOCK_EX|fcntl.LOCK_NB)
                        except BlockingIOError:f.close();continue
                        held=f;ticket.unlink();granted(state,info['group'],mode,now);changed=True;break
                if changed:
                    save_json(SLOTS/'fair-dispatch.json',state)
            if held is None:
                await asyncio.sleep(.2)
        queue_marker(False)
        yield
    finally:
        queue_marker(False)
        if held is not None:
            held.close()
        ticket.unlink(missing_ok=True)
        owner.close()


def record_container_intent(name, phase):
    # Exact native container ownership, before any potentially uncertain Docker POST.
    if "--job" not in sys.argv:
        return
    try:
        job=Path(sys.argv[sys.argv.index("--job")+1])
        directory=job.parent/"native-container-intents"
        directory.mkdir(parents=True,exist_ok=True)
        path=directory/(name+".json")
        data={"name":name,"phase":phase,"pid":os.getpid(),"at":time.time(),"job":str(job)}
        temp=path.with_name(path.name+".tmp")
        temp.write_text(json.dumps(data))
        temp.replace(path)
    except OSError:
        # Evidence failure does not alter the native task's behavior.
        return

