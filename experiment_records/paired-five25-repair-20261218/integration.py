"""No-network host integration test: real UNIX handler and admission, fake upstream."""
import sys,os,json,socket,http.client,tempfile,uuid,time
from unittest.mock import patch
from pathlib import Path as P
L=P.cwd()
sys.path[:0]=[str(L),str(L/'ops'),str(L/'finish')]
from engine import gate
import stream81
from stability import breaker
class StubSocket(socket.socket):
    def getpeername(self):return (gate.PEER,443)
class Upstream:
    posts=0
    status=200
    failed=True
    def __init__(self):
        self.sock=StubSocket()
        self.sock.settimeout(355)
        self.index=0
    def request(self,method,endpoint,*args):
        assert self.sock.getsockopt(socket.IPPROTO_TCP,socket.TCP_KEEPCNT)==46
        assert endpoint=='/v1/responses' and method=='POST'
        Upstream.posts+=1
    def getresponse(self):return self
    def getheader(self,n):
        return {'content-type':'text/event-stream','x-request-id':'offline-trace'}.get(n)
    def read1(self,n):
        self.index+=1
        if self.index==1:return b'data: {"type":"response.created"}\n\n'
        if self.failed:raise http.client.IncompleteRead(b'data: {"type":"res')
        assert self.index==2
        return b'data: {"type":"response.completed","response":{"model":"gpt-6.2-sol","id":"offline","usage":{"input_tokens":10,"output_tokens":1,"total_tokens":11}}}\n\n'
    def close(self):self.sock.close()
def local(sock,path,data,lease):
    with socket.socket(socket.AF_UNIX,socket.SOCK_STREAM) as client:
        client.settimeout(18)
        client.connect(str(sock/'gate.sock'))
        body=json.dumps(data).encode()
        client.sendall(('POST /'+path+' HTTP/1.0\r\nContent-Length: '+str(len(body))+'\r\nX-Lease: '+lease+'\r\n\r\n').encode()+body)
        result=client.makefile('rb').read()
        assert b'200 OK' in result
        return result
def test(failed,root):
    Upstream.failed=failed
    folder=root/('broken' if failed else 'healthy')
    folder.mkdir()
    lease=str(uuid.uuid4())
    try:
        with gate.gate(dict(prefix_spent=0,prefix_requests=0),root/'fake.json',folder) as sock:
            reply=local(sock,'model',dict(model=gate.MODEL,reasoning=dict(effort='low'),stream=True,max_output_tokens=300),lease)
            assert (b'response.completed' in reply)==(not failed)
            if not failed:
                usage=gate.ledger_usage(dict(input_tokens=10,output_tokens=1,total_tokens=11))
                local(sock,'settle',dict(lease=lease,usage=usage),lease)
    except RuntimeError as exc:
        assert failed and str(exc)=='incomplete model ledger',repr(exc)
    log=[json.loads(l) for l in (folder/'host-ledger.jsonl').read_bytes().splitlines()]
    assert log[-1]['event']==('reconciliation_required' if failed else 'settled'),log
    assert any(json.loads(l)['phase']=='transport_ready' for l in (folder/'transport81.jsonl').read_bytes().splitlines())
    assert breaker.failures==int(failed)
    print('PASS',folder.name,[r['event'] for r in log])
stream81.install()
with tempfile.TemporaryDirectory() as name:
    root=P(name)
    (root/'fake.json').write_text('{}')
    class Dummy:
        def __truediv__(self,item):return self
        def read_text(self):return 'offline-ab40'
    with patch.object(gate,'verify',return_value={}),patch.object(P,'home',return_value=Dummy()),patch.object(stream81,'CONNECT',Upstream):
        test(True,root)
        assert Upstream.posts==1
        test(False,root)
        assert Upstream.posts==2
        wait=json.loads((root/'healthy/admission.jsonl').read_text())['wait_s']
        assert 8<wait<14
        print('PASS recovery, no duplicate POST, excluded delay',round(wait,2))
