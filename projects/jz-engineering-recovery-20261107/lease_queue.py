"""Exactly-once website creation with cheap read-only job polling."""
import json
from pathlib import Path
import time
import uuid

def acquire(broker,sites,rpc,case=None,stopped=lambda:False,sleep=time.sleep):
    job=uuid.uuid4().hex
    def marker(waiting):
        if case:
            p=Path(case)/'admission-wait.json';q=p.with_suffix('.lease.tmp')
            q.write_text(json.dumps({'waiting':waiting,'reason':'private website asynchronous initialization queue',
                                     'job_id':job,'model_requests':0,'agent_gui_actions':0,'at':time.time()}));q.replace(p)
    marker(True)
    result=rpc(broker,'/lease/start',{'job_id':job,'sites':sites})
    assert result['job_id']==job
    deadline=time.monotonic()+3600
    while time.monotonic()<deadline:
        if stopped():raise RuntimeError('user_stop')
        marker(True)
        state=rpc(broker,'/lease/poll',{'job_id':job})
        if state['status']=='ready':
            marker(False);return state['result']
        if state['status']=='failed':
            marker(False);raise RuntimeError('backend initialization failed: '+state['error'])
        sleep(3)
    raise TimeoutError('backend job still pending; preserve job ID and do not resubmit')

def case_of(client):
    path=getattr(client,'evidence_directory',None)
    if path:
        for p in [Path(path),*Path(path).parents]:
            if (p/'execution.json').exists():return p
    return None
