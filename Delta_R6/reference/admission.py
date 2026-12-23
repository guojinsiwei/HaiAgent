"""Fair local admission; model slots occupied by R3 stay reserved until each job exits."""
from collections import deque
from contextlib import contextmanager
import time,threading,json
from pathlib import Path

class Admission:
    def __init__(self, count, reserved):
        self.count=count
        self.reserved=reserved
        self.mutex=threading.Condition()
        self.waiters=deque()
        self.live=0
        self.wait={}
        self.totals={}
    @contextmanager
    def slot(self,folder,lease):
        start=time.monotonic()
        token=object()
        with self.mutex:
            self.waiters.append(token)
            self.wait[folder]=start
            try:
                while self.waiters[0]!=token or self.live+self.reserved()>=self.count:
                    self.mutex.wait(0.5)
                self.live+=1
            finally:
                self.waiters.remove(token)
                self.wait.pop(folder,None)
                self.mutex.notify_all()
            seconds=time.monotonic()-start
            self.totals[folder]=self.totals.get(folder,0)+seconds
        try:
            with (folder/'admission.jsonl').open('a') as f:
                print(json.dumps(dict(lease=lease,time=time.time(),wait_s=seconds)),file=f)
            yield
        finally:
            with self.mutex:
                self.live-=1
                self.mutex.notify_all()
    def excluded(self,folder):
        with self.mutex:
            extra=time.monotonic()-self.wait[folder] if folder in self.wait else 0
            return self.totals.get(folder,0)+extra

def stage():
    root=Path.cwd()
    assert root.name=='delta-r52-train-20261215-r3p' and not (root/'campaign.json').exists()
    def edit(name,before,after):
        path=root/name
        assert path.resolve()==path
        data=path.read_text()
        if after in data:return
        assert data.count(before)==1,before
        path.write_text(data.replace(before,after))
    edit('delta2_evo/deployment/gate.py','with SLOTS:', 'with (SLOTS.slot(s.audit,lease) if hasattr(SLOTS,"slot") else SLOTS):')
    edit('delta2_evo/deployment/launch.py','time.monotonic()-begin>(50 if offline else 7200-job[\'prefix_seconds\'])',
         'time.monotonic()-begin>(50 if offline else 7200-job["prefix_seconds"]+excluded(directory))')
    edit('delta2_evo/deployment/launch.py','def solve(*,job,spec,', 'def excluded(directory):\n    from .gate import SLOTS\n    return SLOTS.excluded(directory) if hasattr(SLOTS,"excluded") else 0\n\ndef solve(*,job,spec,')
    edit('engine.py',"    return dict(tokens=tokens,spent=spent,requests=len(req),seconds=tape['elapsed_ms']/1000,",
         """    leases={e['lease'] for e in req}
    waits=lines(audit/'admission.jsonl') if (audit/'admission.jsonl').exists() else []
    excluded=sum(e['wait_s'] for e in waits if e['lease'] in leases)
    return dict(tokens=tokens,spent=spent,requests=len(req),seconds=max(0,tape['elapsed_ms']/1000-excluded),""")
if __name__=='__main__':stage()
