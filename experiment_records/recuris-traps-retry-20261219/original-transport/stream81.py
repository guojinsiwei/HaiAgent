"""R8.1 transport overlay. Do not change the frozen solver or replay a model POST."""
import contextlib,hashlib,json,select,socket,threading,time
from pathlib import Path
from admission import Admission
from engine import gate,check
import resume81

LOCAL=threading.local()
CONNECT=gate.connect
HANDLER=gate.Handler

def replace_once(path,source,updated):
    text=path.read_text()
    check(text.count(source)==1,'transport source drift: '+path.name)
    path.write_text(text.replace(source,updated))

def adapt(tmp):
    w=tmp/'worker.mjs'
    g=tmp/'infra/pair-responses.mjs'
    replace_once(w,"const send=(path,body,lease='',signal)=>","const send=(path,body,lease='',signal,admission)=>")
    replace_once(w,"q.on('error',reject);","""q.on('error',reject);
    // Only the local gate generates 102 replies. They carry no upstream SSE.
    if(admission)q.on('information',info=>{
      if(info.statusCode===102)admission(info.headers['x-local-phase']);
    });""")
    replace_once(w,"post:({body,lease,signal})=>send('/model',body,lease,signal)",
                   "post:({body,lease,signal,admission})=>send('/model',body,lease,signal,admission)")
    replace_once(g,"upstream = await proxy.post({ endpoint, peer, lease, signal:watch.signal, headers,",
        """let queued=null;
        const admission=phase=>{
          if(phase==='queued' && queued===null){
            queued=performance.now();
            watch.close(); // The caller's own cancellation remains active.
          }else if(phase==='admitted' && queued!==null){
            const now=performance.now();
            record('local-admission',{lease,wait_ms:Math.round(now-queued)});
            last=now; queued=null; watch.pulse();
          }
        };
        upstream = await proxy.post({ endpoint, peer, lease, signal:watch.signal, headers, admission,""")

def overlay(job,tmp):
    overrides=resume81.overlay(job,tmp)
    adapt(tmp)
    return overrides

def log(h,phase,**data):
    with (h.server.audit/'transport81.jsonl').open('a') as f:
        print(json.dumps(dict(time=time.time(),phase=phase,lease=h.headers.get('X-Lease'),
                              peer=gate.PEER,requested=gate.MODEL,**data)),file=f)

def alive(h):
    # All body bytes have already been read. No further bytes are expected on
    # this one-shot socket. EOF means the caller has cancelled its request.
    if select.select([h.connection],[],[],0)[0]:
        if not h.connection.recv(1,socket.MSG_PEEK):
            raise ConnectionAbortedError('client closed before send')
        raise ValueError('unexpected pipelined request')

def signal(h,phase):
    alive(h)
    h.connection.sendall(b'HTTP/1.1 102 Processing\r\nX-Local-Phase: '+phase.encode()+b'\r\n\r\n')
    log(h,phase)

class Slots(Admission):
    @contextlib.contextmanager
    def slot(self,folder,lease):
        h=LOCAL.handler
        signal(h,'queued')
        with super().slot(folder,lease):
            signal(h,'admitted')
            yield

class Downstream:
    """Keep reading the independent host meter after a local client departs."""
    def __init__(self,handler,writer):
        self.handler,self.writer,self.lost=handler,writer,False
    def write(self,b):
        if not self.lost:
            try:return self.writer.write(b)
            except (BrokenPipeError,ConnectionResetError):
                self.lost=True
                log(self.handler,'local_disconnect')
        return len(b)
    def __getattr__(self,name):
        return getattr(self.writer,name)

class Handler(HANDLER):
    def do_POST(self):
        if self.path!='/model':return super().do_POST()
        LOCAL.handler=self
        old=self.wfile
        self.wfile=Downstream(self,old)
        try:return super().do_POST()
        finally:
            self.wfile=old
            del LOCAL.handler

def keepalive(sock):
    sock.setsockopt(socket.SOL_SOCKET,socket.SO_KEEPALIVE,1)
    for opt,value in ((socket.TCP_KEEPIDLE,20),(socket.TCP_KEEPINTVL,10),(socket.TCP_KEEPCNT,12)):
        sock.setsockopt(socket.IPPROTO_TCP,opt,value)

def connect():
    h=LOCAL.handler
    alive(h)
    c=CONNECT() # pinned TLS, retries only while dialing, before HTTP
    try:
        check(c.sock.getpeername()[0]==gate.PEER,'unexpected peer')
        from stability import keepalive as tuned_keepalive
        check(tuned_keepalive(c.sock),'TCP keepalive unavailable')
        log(h,'transport_ready',keepidle=8,keepintvl=8,keepcnt=46,timeout=c.sock.gettimeout())
        request,response=c.request,c.getresponse
        def send(*args,**kwargs):
            alive(h)
            log(h,'post')
            try:return request(*args,**kwargs)
            except OSError as exc:
                log(h,'write_error',kind=type(exc).__name__)
                raise
        def receive():
            try:r=response()
            except Exception as exc:
                log(h,'headers_error',kind=type(exc).__name__)
                raise
            rid=gate.metadata(r.getheader('x-request-id') or r.getheader('request-id'))
            log(h,'headers',request_id=rid,status=r.status)
            read=r.read1
            last=time.monotonic()
            size=0
            def read_chunk(n):
                nonlocal last,size
                try:b=read(n)
                except Exception as exc:
                    log(h,'read_error',kind=type(exc).__name__,request_id=rid,
                        received=size,idle_s=round(time.monotonic()-last,3))
                    raise
                if not b:log(h,'eof',received=size,request_id=rid)
                if b:
                    from stability import breaker
                    breaker.beat(h.headers.get('X-Lease'))
                size+=len(b);last=time.monotonic()
                return b
            r.read1=read_chunk
            return r
        c.request,c.getresponse=send,receive
        return c
    except Exception:
        c.close()
        raise

def install():
    import engine
    check(hashlib.sha256(Path(gate.__file__).read_bytes()).hexdigest()==
          '7fc8dabae78b37ff4207b59576da35c1a4c411dad5383b3a43a99747b5ebabc1','gate drift')
    engine.prepare_files=overlay
    gate.Handler=Handler
    gate.SLOTS=Slots(4,lambda:0)
    gate.connect=connect
