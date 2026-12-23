"""Transport-only overlay. No model POST replay and no changes to solver or scoring."""
import time,socket,json,threading
def keepalive(sock):
    sock.setsockopt(socket.SOL_SOCKET,socket.SO_KEEPALIVE,1)
    for key,value in [(socket.TCP_KEEPIDLE,8),(socket.TCP_KEEPINTVL,8),(socket.TCP_KEEPCNT,46)]:
        sock.setsockopt(socket.IPPROTO_TCP,key,value)
    return bool(sock.getsockopt(socket.SOL_SOCKET,socket.SO_KEEPALIVE))

class Breaker:
    def __init__(self,clock=time.monotonic):
        self.clock=clock
        self.lock=threading.Lock()
        self.until=self.next=0
        self.failures=0
        self.inflight={}
    def admit(self,key):
        with self.lock:
            now=self.clock()
            if now<max(self.next,self.until):return False
            if self.failures and self.inflight:return False
            if any(now-t>45 for t in self.inflight.values()):return False
            self.inflight[key]=now
            self.next=now+0.65
            return True
    def beat(self,key):
        with self.lock:
            if key in self.inflight:self.inflight[key]=self.clock()
    def finish(self,key,ok):
        with self.lock:
            entered=self.inflight.pop(key,None)
            if entered is None:return
            if not ok:
                self.failures=min(4,self.failures+1)
                self.until=self.clock()+10*2**(self.failures-1)
            elif entered>=self.until:self.failures=0

breaker=Breaker()
def install(d,edit,copy):
    from pathlib import Path
    copy(Path(__file__).resolve(),d/'stability.py')
    p=d/'finish/stream81.py'
    edit(p,'        keepalive(c.sock)',"""        from stability import keepalive as tuned_keepalive
        check(tuned_keepalive(c.sock),'TCP keepalive unavailable')
        log(h,'transport_ready',keepidle=8,keepintvl=8,keepcnt=46,timeout=c.sock.gettimeout())""")
    edit(p,'                size+=len(b);last=time.monotonic()',"""                if b:
                    from stability import breaker
                    breaker.beat(h.headers.get('X-Lease'))
                size+=len(b);last=time.monotonic()""")
    p=d/'admission.py'
    edit(p,'class Admission:', 'from stability import breaker\nclass Admission:')
    edit(p,'self.live+self.reserved()>=self.count:', 'self.live+self.reserved()>=self.count or not breaker.admit(lease):')
    edit(p,'                    self.mutex.wait(0.5)','                    self.mutex.wait(0.15)')
    edit(p,'                self.live-=1',"""                good=False
                try:
                    with (folder/'host-ledger.jsonl').open('rb') as journal:
                        row=json.loads(list(journal)[-1])
                    good=row.get('lease')==lease and row.get('event')=='terminal'
                except (OSError,ValueError,IndexError):pass
                breaker.finish(lease,good)
                self.live-=1""")
