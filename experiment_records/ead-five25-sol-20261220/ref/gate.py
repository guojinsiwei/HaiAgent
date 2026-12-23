"""Per-task UNIX socket. Only the host can read the experiment key."""
import contextlib, http.client, json, os, socket, socketserver, ssl, sys, time
import tempfile, threading, re
from datetime import datetime,timezone
from http.server import BaseHTTPRequestHandler
from pathlib import Path
from urllib.request import urlopen

HOST="api-cn.relaycore.cn"
PEER="86.53.207.207"
ENDPOINT=f"https://{HOST}/v1/responses"
MODEL="gpt-6.2-sol"
SLOTS=threading.BoundedSemaphore(4)
lock=threading.Lock()
proof=None

def dial():
    sock=socket.socket(socket.AF_INET,socket.SOCK_STREAM)
    try:
        sock.settimeout(9)
        sock.setsockopt(socket.IPPROTO_TCP,socket.TCP_MAXSEG,1100)
        sock.connect((PEER,443))
        tls=ssl.create_default_context().wrap_socket(sock,server_hostname=HOST)
        if tls.getpeername()[0]!=PEER: raise OSError("route mismatch")
        tls.settimeout(355)
        c=http.client.HTTPSConnection(HOST)
        c.sock=tls
        c.auto_open=False
        return c
    except Exception:
        sock.close()
        raise

def connect():
    # Only retry before passing the socket to the HTTP caller.
    for i in range(4):
        try:
            return dial()
        except (TimeoutError, ConnectionError):
            if i==3:raise
            time.sleep(1)

def _ingress_probe(source=None):
    from urllib.error import URLError
    for attempt in range(3):
        try:
            if source is not None:
                with urlopen(source,timeout=15) as response:
                    return json.load(response)
            # One pinned TLS dial per HEAD attempt, no nested connect retries.
            with contextlib.closing(dial()) as c:
                c.sock.settimeout(15)
                tls=c.sock.version()
                c.request('HEAD','/v1/responses',headers={'Connection':'close'})
                return tls,c.getresponse().status
        except (OSError,http.client.IncompleteRead) as exc:
            cause=exc.reason if isinstance(exc,URLError) else exc
            transient=isinstance(cause,(ssl.SSLEOFError,TimeoutError,ConnectionError,
                                        http.client.IncompleteRead)) or (
                isinstance(cause,ssl.SSLError) and
                getattr(cause,'reason',None)=='UNEXPECTED_EOF_WHILE_READING')
            if not transient or attempt==2:
                raise
            time.sleep(2**attempt)

def verify():
    global proof
    with lock:
        if proof and time.time()-datetime.fromisoformat(proof['utc']).timestamp()<1200:
            return proof
        origins=[]
        for source in [f'https://ipinfo.io/{PEER}/json', f'https://ipwho.is/{PEER}']:
            info=_ingress_probe(source)
            if (info.get('ip'),info.get('country_code') or info.get('country'),info.get('city'))!=(PEER,'GB','London'):
                raise RuntimeError("unverified ingress")
            origins.append(dict(source=source,country='GB',city='London'))
        tls,status=_ingress_probe()
        if not 200<=status<500 or status in (408,429):raise RuntimeError("unavailable model ingress")
        proof=dict(utc=datetime.now(timezone.utc).isoformat(),endpoint=ENDPOINT,host=HOST,peer=PEER,
                   tls=tls,http_head=status,fallback=False,origins=origins)
        return proof

def ledger_usage(usage):
    """Match infra/stream.mjs. A missing or invalid bill must stay pending."""
    if not isinstance(usage,dict):return None
    details=usage.get('input_tokens_details')
    if not isinstance(details,dict):details={}
    numbers=[usage.get('input_tokens'),usage.get('output_tokens'),usage.get('total_tokens')]
    for name in ('cached_tokens','cache_write_tokens'):
        value=details.get(name)
        numbers.append(0 if value is None else value)
    if not all(type(v) in (int,float) and 0<=v<2**53 and int(v)==v for v in numbers):return None
    inp,out,total,read,written=map(int,numbers)
    if inp+out!=total or read+written>inp:return None
    return dict(input_tokens=inp-read-written,output_tokens=out,
                cache_read_input_tokens=read,cache_creation_input_tokens=written)

def metadata(value):
    if not isinstance(value,str):return None
    return re.sub(r'(?i)(?:\b(?:sk-|rk-)[\w-]+|bearer\s+\S+)','[redacted]',value.strip()[:256]) or None

class TerminalMeter:
    """Observe complete SSE frames without changing the bytes sent to DSH."""
    def __init__(self):
        self.buf=bytearray()
        self.last_cr=False
        self.size=0
        self.first=True

    def feed(self,chunk):
        self.size+=len(chunk)
        if self.size>16*1024**2:raise ValueError('response size')
        eof=not chunk
        if self.last_cr and chunk.startswith(b'\n'):chunk=chunk[1:]
        self.last_cr=chunk.endswith(b'\r')
        start=max(0,len(self.buf)-1)
        self.buf.extend(b'\n\n' if eof else chunk.replace(b'\r\n',b'\n').replace(b'\r',b'\n'))
        while (end:=self.buf.find(b'\n\n',start))>=0:
            frame=self.buf[:end]
            del self.buf[:end+2]
            start=0
            if self.first:
                frame=frame.removeprefix(b'\xef\xbb\xbf')
                self.first=False
            fields=[line[5:].removeprefix(b' ') for line in frame.split(b'\n')
                    if line==b'data' or line.startswith(b'data:')]
            data=b'\n'.join(fields).strip()
            if not data:continue
            if data==b'[DONE]':return dict(kind='done_without_receipt',usage=None)
            try:event=json.loads(data.decode('utf8'))
            except (ValueError,RecursionError):continue
            if not isinstance(event,dict):continue
            kind=event.get('type')
            if kind not in ('response.completed','response.failed','response.incomplete'):continue
            response=event.get('response')
            if not isinstance(response,dict):response={}
            return dict(kind=kind,usage=ledger_usage(response.get('usage')),
                        response_id=metadata(response.get('id')),model=metadata(response.get('model')),
                        model_version=metadata(response.get('model_version') or response.get('modelVersion')),
                        model_snapshot=metadata(response.get('model_snapshot') or response.get('modelSnapshot')),
                        system_fingerprint=metadata(response.get('system_fingerprint')))

class Handler(BaseHTTPRequestHandler):
    def log_message(self,*args):pass
    def do_POST(self):
        s=self.server
        lease=None
        try:
            size=int(self.headers['Content-Length'])
            if not 0<size<16*1024**2:raise ValueError('body')
            body=self.rfile.read(size)
            if len(body)!=size:raise ValueError('truncated body')
            obj=json.loads(body)
            if self.path=='/settle':
                lease=obj['lease']
                usage=obj['usage']
                if (not isinstance(usage,dict) or usage!=s.metered.get(lease)
                    or not all(type(x)==int for x in usage.values())):
                    self.send_error(409,'unverified settlement');return
                # Retrying an ACK lost on the local socket must not rebill the POST.
                if lease in s.pending:
                    spent=s.spent+sum(usage.values())*3+usage['output_tokens']*12
                    s.log('settled',lease=lease,usage=usage,spent=spent)
                    s.spent=spent
                    s.pending.remove(lease)
                self.send_response(200);self.end_headers();return
            lease=self.headers['X-Lease']
            if self.path!='/model' or not re.fullmatch('[a-f0-9-]{36}',lease) or lease in s.seen:raise ValueError('lease')
            if (obj.get('model')!=MODEL or obj.get('reasoning',{}).get('effort')!='low'
                or obj.get('stream') is not True or type(obj.get('max_output_tokens'))!=int
                or not 1<=obj['max_output_tokens']<=16384):
                raise ValueError('model')
            if s.prefix_requests and not (s.audit/'prefix-proof.json').is_file():raise ValueError('prefix not matched')
            if len(s.seen)+s.prefix_requests>=400 or s.spent+(len(s.pending)+1)*629760>50000000:raise ValueError('budget')
            s.seen.add(lease);s.pending.add(lease)
            s.log('reserved',lease=lease,model=MODEL)
            if s.offline:
                self.send_error(503,'offline-preflight');return
            with (SLOTS.slot(s.audit,lease) if hasattr(SLOTS,"slot") else SLOTS):
                verify()
                with contextlib.closing(connect()) as c:
                    key=(Path.home()/'.config/hld-benchmark-credentials/relaycore-gpt-ab40.key').read_text().strip()
                    if not key.endswith('ab40'):raise ValueError('credential')
                    c.request('POST','/v1/responses',body,{'Content-Type':'application/json','Accept':'text/event-stream',
                              'Authorization':'Bearer '+key,'Connection':'close'})
                    r=c.getresponse()
                    request_id=metadata(r.getheader('x-request-id') or r.getheader('request-id'))
                    s.log('headers',lease=lease,status=r.status,request_id=request_id,
                          model_version=metadata(r.getheader('x-model-version')),
                          model_snapshot=metadata(r.getheader('x-model-snapshot')),
                          system_fingerprint=metadata(r.getheader('x-system-fingerprint')))
                    self.send_response(r.status)
                    if request_id:self.send_header('x-request-id',request_id)
                    for k in ('content-type','x-model-version','x-model-snapshot','x-system-fingerprint'):
                        if r.getheader(k):self.send_header(k,r.getheader(k))
                    self.end_headers()
                    # The same serial socket serves /settle. Do not wait for a
                    # trailing [DONE] or TCP close once the final frame arrives.
                    meter=TerminalMeter() if 200<=r.status<300 and 'text/event-stream' in (r.getheader('content-type') or '') else None
                    with contextlib.closing(r):
                        while True:
                            chunk=r.read1(65536)
                            receipt=meter.feed(chunk) if meter else None
                            if receipt:
                                s.log('terminal',lease=lease,request_id=request_id,**receipt)
                                if receipt['usage'] is not None:s.metered[lease]=receipt['usage']
                            if chunk:self.wfile.write(chunk)
                            if receipt or not chunk:break
        except Exception as exc:
            s.log('error',kind=type(exc).__name__,lease=metadata(lease))
            self.close_connection=True

@contextlib.contextmanager
def gate(job,policy,out,offline=False):
    ingress=verify()
    (out/'ingress.json').write_text(json.dumps(ingress))
    with tempfile.TemporaryDirectory(prefix='evo-',dir='/tmp') as tmp:
        root=Path(tmp)
        (root/'config.json').write_text(json.dumps(dict(job=job,ingress=ingress)))
        (root/'policy.json').write_bytes(policy.read_bytes())
        with socketserver.UnixStreamServer(str(root/'gate.sock'),Handler) as s:
            s.pending=set();s.seen=set();s.metered={};s.audit=out;s.spent=job['prefix_spent'];s.prefix_requests=job['prefix_requests'];s.offline=offline
            def log(event,**kwargs):
                with (out/'host-ledger.jsonl').open('a') as f:
                    print(json.dumps(dict(event=event,time=time.time(),peer=PEER,spent=s.spent)|kwargs),file=f)
            s.log=log
            thread=threading.Thread(target=s.serve_forever,daemon=True)
            thread.start()
            try:yield root
            finally:
                s.shutdown();thread.join()
                if not offline:
                    for lease in s.pending:
                        log('reconciliation_required',lease=lease,usage=s.metered.get(lease))
            if not offline and (s.pending or not s.seen):raise RuntimeError("incomplete model ledger")
