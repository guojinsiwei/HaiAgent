from delta_live import *
import threading
from collections import deque
health=deque(maxlen=20)
mutex=threading.Lock()
class PairedClient(Client):
    def ask(self,*args,**kwargs):
        for i in range(4):
            with mutex:
                if (len(health)>=10 and not any(list(health)[-10:])) or (len(health)==20 and sum(health)<5):
                    raise Fault('protocol unhealthy; paused')
            try:
                v=super().ask(*args,**kwargs)
                with mutex:health.append(1)
                return v
            except Budget:raise
            except Fault as e:
                with mutex:health.append(0)
                if i==3 or str(e) not in (*EMPTY,'Fault: thinking on','Fault: unaccounted output tokens'):raise
                time.sleep(2**i)
def lockplan(tag,files,spec):
    cfg=config()
    contract()
    return freeze(tag,files+['delta_transport.py','delta_live.py','delta_twins.py','wire.py','route.py'],
       dict(**spec,effective_config=cfg,baseline_config=mkplan()['config'],reject='explicit thinking or implausible token counters; up to four protocol attempts, do not count rejected samples'))

