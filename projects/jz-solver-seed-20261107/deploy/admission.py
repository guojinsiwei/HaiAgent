"""FIFO admission outside GUI reset and model budgets; one lock per live episode."""
from contextlib import contextmanager
import fcntl
import json
import os
from pathlib import Path
import time
import uuid


@contextmanager
def episode_slot(root, case, stop):
    gate=Path(root)/'episode-slots';queue=gate/'queue';queue.mkdir(parents=True,exist_ok=True)
    ticket=queue/(str(time.monotonic_ns()).zfill(22)+'-'+uuid.uuid4().hex)
    hidden=ticket.with_name('.'+ticket.name)
    owner=hidden.open('x');fcntl.flock(owner,fcntl.LOCK_EX);hidden.replace(ticket)
    state=Path(case)/'admission-wait.json'
    def status(waiting):
        staged=state.with_suffix('.tmp')
        staged.write_text(json.dumps(dict(pid=os.getpid(),at=time.time(),waiting=waiting,
                            model_requests=0,agent_gui_actions=0,reason='FIFO two-desktop episode admission')))
        staged.replace(state)
    status(True);held=None
    try:
        while held is None:
            if stop():raise RuntimeError('user_stop')
            with (gate/'dispatch.lock').open('a') as lock:
                fcntl.flock(lock,fcntl.LOCK_EX)
                first=None
                for peer in sorted(p for p in queue.iterdir() if not p.name.startswith('.')):
                    if peer==ticket:first=peer;break
                    try:
                        with peer.open() as f:
                            try:fcntl.flock(f,fcntl.LOCK_EX|fcntl.LOCK_NB)
                            except BlockingIOError:first=peer;break
                            peer.unlink(missing_ok=True)
                    except FileNotFoundError:continue
                if first==ticket:
                    maximum=json.loads((Path(root)/'infrastructure-admission.json').read_text())['max_desktops']
                    for index in range(maximum):
                        f=(gate/('slot-%d.lock'%index)).open('a')
                        try:fcntl.flock(f,fcntl.LOCK_EX|fcntl.LOCK_NB)
                        except BlockingIOError:f.close();continue
                        held=f;ticket.unlink();break
            if held is None:time.sleep(.2)
        status(False)
        yield
    finally:
        if held is not None:held.close()
        ticket.unlink(missing_ok=True);owner.close()
