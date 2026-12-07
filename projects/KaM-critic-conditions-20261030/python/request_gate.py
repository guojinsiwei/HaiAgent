"""Cross-process CPU request admission. Never retries or bills upstream itself."""
from contextlib import contextmanager
from pathlib import Path
import fcntl
import json
import os
import time


@contextmanager
def _state(config):
    root=Path(config['transport_gate_directory'])
    # State and slots are precreated by the host owner. Containers must not
    # replace them with root-owned inodes or expose request headers/payloads.
    with (root/'health.json').open('r+') as f:
        fcntl.flock(f,fcntl.LOCK_EX)
        try:value=json.loads(f.read() or '{}')
        except ValueError:value={'consecutive_failures':3,'retry_at':time.time()+10,'health_file_recovered':True}
        try:
            yield value
            f.seek(0);f.truncate();json.dump(value,f);f.flush()
        finally:fcntl.flock(f,fcntl.LOCK_UN)


def health(config,success,category=''):
    if not config.get('transport_gate_directory'):return
    with _state(config) as state:
        state['last_event']=time.time()
        if success:
            state['consecutive_failures']=0
            state['retry_at']=0
            state['last_success']=time.time()
        else:
            count=state.get('consecutive_failures',0)+1
            state['consecutive_failures']=count
            state['last_error_category']=str(category)[:80]
            if count>=3:state['retry_at']=time.time()+min(120,10*2**min(count-3,3))


@contextmanager
def request_slot(config):
    name=config.get('transport_gate_directory')
    if not name:
        yield
        return
    root=Path(name)
    acquired=None
    while acquired is None:
        # Re-read admission settings while waiting. A lower limit only prevents
        # new admissions; existing requests retain their locks and finish.
        limit=_limit(root)
        with _state(config) as state:delay=max(0,state.get('retry_at',0)-time.time())
        if delay:
            time.sleep(min(delay,1));continue
        for i in range(limit):
            f=(root/f'slot-{i}.lock').open('r+')
            try:fcntl.flock(f,fcntl.LOCK_EX|fcntl.LOCK_NB)
            except BlockingIOError:f.close();continue
            # A settings update can happen after the scan began. Revalidate
            # admission after locking, before starting a request under old limits.
            try:allowed=i<_limit(root)
            except BaseException:f.close();raise
            if not allowed:f.close();continue
            acquired=f;break
        if acquired is None:time.sleep(.15)
    try:yield
    finally:
        fcntl.flock(acquired,fcntl.LOCK_UN);acquired.close()


def _limit(root):
    limit=json.loads((root/'settings.json').read_text())['max_inflight']
    if not isinstance(limit,int) or isinstance(limit,bool) or not 1<=limit<=32:raise ValueError('Invalid shared transport concurrency')
    return limit


@contextmanager
def controller_slot(config):
    """Optional independent startup pool; no model health cooldown is shared."""
    name=config.get('controller_gate_directory')
    if not name:
        yield
        return
    with request_slot({'transport_gate_directory':name}):yield
