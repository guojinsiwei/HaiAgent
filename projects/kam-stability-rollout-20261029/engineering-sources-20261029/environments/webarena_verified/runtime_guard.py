"""CPU environment admission and read-only Docker transport recovery.

Never replay an ambiguous GUI action or a container create request.
"""
import contextlib,fcntl,json,os,time,uuid
from pathlib import Path

CONTROL=Path('/data/share/lizh639/kam-stability-rollout-20261029/control/environment-start')

@contextlib.contextmanager
def startup_slot(label):
    CONTROL.mkdir(exist_ok=True)
    started=time.monotonic();selected=None;slot=None
    # Slot zero cooperates with existing workers holding the original lock.
    while selected is None:
        for index in range(2):
            name='environment-start.lock' if index==0 else 'environment-start-'+str(index)+'.lock'
            handle=(CONTROL/name).open('a')
            try:fcntl.flock(handle,fcntl.LOCK_EX|fcntl.LOCK_NB)
            except BlockingIOError:handle.close();continue
            selected=handle;slot=index;break
        if selected is None:
            if time.monotonic()-started>14400:raise TimeoutError('Environment admission wait exceeded four hours')
            time.sleep(1)
    try:
        with (CONTROL/'startup-events.jsonl').open('a') as f:
            f.write(json.dumps(dict(time=time.time(),pid=os.getpid(),label=label,event='acquired',slot=slot,wait_seconds=time.monotonic()-started))+'\n')
        yield
    finally:
        with (CONTROL/'startup-events.jsonl').open('a') as f:
            f.write(json.dumps(dict(time=time.time(),pid=os.getpid(),label=label,event='released',slot=slot))+'\n')
        selected.close()


def install_docker_reads():
    from docker.api.client import APIClient
    from requests.exceptions import ConnectionError,Timeout
    if getattr(APIClient,'_repair2_reads',False):return
    original=APIClient._get
    def get(self,*args,**kwargs):
        # GET/inspect only; retries cannot create containers or replay exec/actions.
        for attempt in range(4):
            try:return original(self,*args,**kwargs)
            except (ConnectionError,Timeout):
                if attempt==3:raise
                time.sleep(2*(attempt+1))
    APIClient._get=get;APIClient._repair2_reads=True

def create_named(client,image,**kwargs):
    from requests.exceptions import ConnectionError,Timeout
    from docker.errors import NotFound
    name=kwargs.setdefault('name','opencua-r2-'+uuid.uuid4().hex[:16])
    try:return client.containers.create(image,**kwargs)
    except (ConnectionError,Timeout):
        # Unknown create outcome: reconcile by unique name, never create a duplicate.
        for _ in range(6):
            try:return client.containers.get(name)
            except NotFound:time.sleep(5)
        raise

def start_known(container):
    from requests.exceptions import ConnectionError,Timeout
    try:container.start()
    except (ConnectionError,Timeout):
        for _ in range(6):
            container.reload()
            if container.status=='running':return
            time.sleep(5)
        raise

def run_named(client,image,**kwargs):
    container=create_named(client,image,**kwargs)
    start_known(container)
    return container

def wait_exit(container,timeout):
    from requests.exceptions import ConnectionError,Timeout
    deadline=time.monotonic()+timeout
    while time.monotonic()<deadline:
        try:
            container.reload()
            if container.status in ('exited','dead'):
                return {'StatusCode':container.attrs['State']['ExitCode']}
        except (ConnectionError,Timeout):pass
        time.sleep(5)
    raise TimeoutError('Worker execution deadline exceeded; inspect retained container')

def cleanup(container,out):
    """Cleanup failures are recorded separately and never overwrite task results."""
    if container is None:return
    try:
        container.reload()
        if container.status=='running':container.stop(timeout=60)
        if out is not None:Path(out,'container.log').write_bytes(container.logs())
    except Exception as exc:
        if out is not None:
            with Path(out,'cleanup-errors.jsonl').open('a') as f:
                f.write(json.dumps(dict(time=time.time(),container=container.id,error=type(exc).__name__+': '+str(exc)[:400]))+'\n')

def create_network_named(client,name,**kwargs):
    """Resolve an ambiguous create by unique name; never send create twice."""
    from requests.exceptions import ConnectionError,Timeout
    from docker.errors import NotFound
    try:return client.networks.create(name,**kwargs)
    except (ConnectionError,Timeout):
        for _ in range(60):
            try:return client.networks.get(name)
            except (NotFound,ConnectionError,Timeout):time.sleep(5)
        raise
