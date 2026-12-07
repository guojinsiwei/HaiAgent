"""CPU environment admission and read-only Docker transport recovery.

Never replay an ambiguous GUI action or a container create request.
"""
import contextlib,fcntl,json,os,time,uuid
from pathlib import Path

CONTROL=Path(os.environ.get('KAM_ENVIRONMENT_CONTROL',str(Path(__file__).resolve().parents[2]/'control/environment-start')))
DOCKER_TIMEOUT=1800
RECONCILE_SECONDS=7200

def diagnostic(operation,name,error):
    CONTROL.mkdir(parents=True,exist_ok=True)
    with (CONTROL/'docker-recovery.jsonl').open('a') as f:
        f.write(json.dumps(dict(time=time.time(),pid=os.getpid(),operation=operation,
            object=name,error=type(error).__name__))+'\n')

@contextlib.contextmanager
def startup_slot(label):
    CONTROL.mkdir(exist_ok=True)
    started=time.monotonic();selected=None;slot=None
    # Slot zero cooperates with existing workers holding the original lock.
    while selected is None:
        limit=json.loads(Path('/data/share/lizh639/gui-seed-selection-20261030/control/scheduler/settings.json').read_text()).get('environment_start_limit',2)
        if type(limit) is not int or not 1<=limit<=16:raise ValueError('Invalid environment startup limit')
        for index in range(limit):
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
        # Admit another CPU VM only while memory for it remains available.
        while int(next(line.split()[1] for line in Path('/proc/meminfo').read_text().splitlines() if line.startswith('MemAvailable:')))<24*1024*1024:
            time.sleep(5)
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
    from docker.errors import NotFound,APIError
    name=kwargs.setdefault('name','suz-sem50-os-'+uuid.uuid4().hex[:16])
    client.api.timeout=DOCKER_TIMEOUT
    deadline=time.monotonic()+RECONCILE_SECONDS
    try:return client.containers.create(image,**kwargs)
    except (ConnectionError,Timeout) as exc:diagnostic('create',name,exc)
    # A transient inspect timeout must not abort reconciliation. A unique name
    # identifies this request; no create replay and no duplicate worker is issued.
    while time.monotonic()<deadline:
        try:
            container=client.containers.get(name)
            labels=container.attrs.get('Config',{}).get('Labels') or {}
            if any(labels.get(k)!=v for k,v in kwargs.get('labels',{}).items()):
                raise RuntimeError('Reconciled container ownership mismatch: '+name)
            return container
        except (NotFound,ConnectionError,Timeout) as exc:
            diagnostic('inspect_create',name,exc);time.sleep(5)
    raise TimeoutError('Container creation outcome unresolved; unique name retained: '+name)

def start_known(container):
    from requests.exceptions import ConnectionError,Timeout
    deadline=time.monotonic()+RECONCILE_SECONDS
    try:container.start();return
    except (ConnectionError,Timeout) as exc:diagnostic('start',container.id,exc)
    while time.monotonic()<deadline:
        try:
            container.reload()
            if container.status in ('running','exited','dead'):return
            # Starting the same CREATED container is idempotent. Never restart a
            # terminated worker: that could replay paid calls or GUI mutations.
            if container.status=='created':container.start();return
        except (ConnectionError,Timeout) as exc:diagnostic('inspect_start',container.id,exc)
        time.sleep(5)
    raise TimeoutError('Container start outcome unresolved: '+container.id)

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
    from requests.exceptions import ConnectionError,Timeout
    from docker.errors import NotFound
    client.api.timeout=DOCKER_TIMEOUT
    deadline=time.monotonic()+RECONCILE_SECONDS
    try:return client.networks.create(name,**kwargs)
    except (ConnectionError,Timeout) as exc:diagnostic('network_create',name,exc)
    while time.monotonic()<deadline:
        try:return client.networks.get(name)
        except (NotFound,ConnectionError,Timeout) as exc:
            diagnostic('network_inspect',name,exc);time.sleep(5)
    raise TimeoutError('Network creation outcome unresolved: '+name)
