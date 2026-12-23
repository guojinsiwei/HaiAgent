"""One pinned TLS/H2 connection per physical request. No retries after POST."""
import sys,ssl,socket,time,os,contextlib
from pathlib import Path
from collections import deque
sys.path.insert(0,str(Path(__file__).resolve().parent/'deps'))
from h2.connection import H2Connection
from h2.config import H2Configuration
from h2 import events as E
from hpack import NeverIndexedHeaderTuple
HOST='api-cn.relaycore.cn'
IP='86.53.207.207'
IDLE=355
class Link:
    def __init__(self,sock,log):
        self.sock=sock
        self.log=log
        self.h=H2Connection(config=H2Configuration(client_side=True,header_encoding='utf-8'))
        self.buf=deque()
        self.headers={}
        self.status=None
        self.ended=self.sent=False
        self.ping=None
        self.last=time.monotonic()
        self.probes=0
        self.h.initiate_connection()
        self.h.update_settings({2:0})
        self.probe()
        while self.ping is not None:self.receive(12)
    def flush(self):
        out=self.h.data_to_send()
        if out:self.sock.sendall(out)
    def probe(self):
        self.ping=os.urandom(8)
        self.when=time.monotonic()
        self.h.ping(self.ping)
        self.flush()
    def receive(self,limit=IDLE):
        while True:
            now=time.monotonic()
            if now-self.last>=limit:
                self.log('h2_timeout',unanswered_ping=self.ping is not None,ack_count=self.probes)
                raise TimeoutError('no application data')
            if not self.ping and now-max(self.when,self.last)>=10:self.probe()
            previous=self.sock.gettimeout()
            try:
                self.sock.settimeout(max(.01,min(10,limit-(now-self.last))))
                try:raw=self.sock.recv(65536)
                except socket.timeout:continue
            finally:self.sock.settimeout(previous)
            if not raw:raise ConnectionError('HTTP/2 closed without END_STREAM')
            break
        for event in self.h.receive_data(raw):
            if isinstance(event,E.PingAckReceived) and event.ping_data==self.ping:
                self.ping=None
                self.probes+=1
                self.log('h2_ack',rtt_ms=round(1000*(time.monotonic()-self.when)),probe=self.probes)
            elif isinstance(event,E.ResponseReceived):
                for k,v in event.headers:
                    if k==':status':self.status=int(v)
                    elif k in self.headers:self.headers[k]+=', '+v
                    else:self.headers[k]=v
                self.last=time.monotonic()
            elif isinstance(event,E.DataReceived):
                self.h.acknowledge_received_data(event.flow_controlled_length,event.stream_id)
                if event.data:
                    self.buf.append(event.data)
                    self.last=time.monotonic()
            elif isinstance(event,E.StreamEnded):self.ended=True
            elif isinstance(event,E.StreamReset):
                self.log('h2_reset',code=int(event.error_code))
                raise ConnectionError('stream reset')
            elif isinstance(event,E.ConnectionTerminated) and not self.ended:
                self.log('h2_goaway',code=int(event.error_code))
                raise ConnectionError('early GOAWAY')
        self.flush()
    def request(self,method,path,body=b'',headers=None):
        if self.sent or path!='/v1/responses' or method not in ('HEAD','POST'):raise ValueError('request outside scope')
        self.sent=True
        pairs=[(':method',method),(':scheme','https'),(':authority',HOST),(':path',path)]
        for k,v in (headers or {}).items():
            k=k.lower()
            if k=='authorization':pairs.append(NeverIndexedHeaderTuple(k,v))
            elif k in ('content-type','accept'):pairs.append((k,v))
            elif k!='connection':raise ValueError('unknown outgoing header')
        if body:pairs.append(('content-length',str(len(body))))
        self.last=time.monotonic()
        self.h.send_headers(1,pairs,end_stream=not body)
        self.flush()
        offset=0
        while offset<len(body):
            n=min(self.h.local_flow_control_window(1),self.h.max_outbound_frame_size,len(body)-offset)
            if n<=0:
                self.receive()
                if self.status is not None:break
                continue
            self.h.send_data(1,body[offset:offset+n],end_stream=offset+n==len(body))
            self.flush()
            offset+=n
        self.last=time.monotonic()
    def getresponse(self):
        while self.status is None:self.receive()
        return self
    def getheader(self,k,default=None):return self.headers.get(k.lower(),default)
    def read1(self,n):
        while not self.buf and not self.ended:self.receive()
        if not self.buf:return b''
        b=self.buf.popleft()
        if len(b)>n:self.buf.appendleft(b[n:])
        return b[:n]
    def close(self):self.sock.close()
def dial(log):
    ctx=ssl.create_default_context()
    ctx.set_alpn_protocols(['h2'])
    s=socket.socket(socket.AF_INET,socket.SOCK_STREAM)
    try:
        s.setsockopt(socket.IPPROTO_TCP,socket.TCP_MAXSEG,1100)
        s.settimeout(9)
        s.connect((IP,443))
        s=ctx.wrap_socket(s,server_hostname=HOST)
        if s.getpeername()[0]!=IP or s.selected_alpn_protocol()!='h2':raise OSError('wrong peer or ALPN')
        s.settimeout(IDLE)
        return Link(s,log)
    except Exception:
        s.close()
        raise
def attach(gate,stream):
    assert gate.PEER==IP and gate.HOST==HOST and gate.MODEL=='gpt-6.2-sol'
    def connect():
        h=stream.LOCAL.handler
        def log(phase,**data):stream.log(h,phase,**data)
        for i in range(4):
            stream.alive(h)
            gate.verify()
            try:return dial(log)
            except OSError as exc:
                log('h2_before_post',kind=type(exc).__name__,attempt=i+1)
                if i==3:raise
                time.sleep(2**i)
    stream.CONNECT=connect
if __name__=='__main__':
    with contextlib.closing(dial(lambda phase,**kv:print(phase,kv))) as c:
        c.request('HEAD','/v1/responses')
        r=c.getresponse()
        print('H2 HEAD',r.status,c.sock.getpeername()[0])
        assert 200<=r.status<500 and r.status not in (408,429)
