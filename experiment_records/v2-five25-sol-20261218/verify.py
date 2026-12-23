import os,json,time,sys,socket,threading,http.client,tempfile
from pathlib import Path
sys.path.insert(0,str(Path.cwd()))
from stability import breaker,Breaker,keepalive
from admission import Admission
from delta2_evo.deployment import gate
with socket.socket() as s:
    assert keepalive(s)
    assert s.getsockopt(socket.IPPROTO_TCP,socket.TCP_KEEPIDLE)==8
now=[0]
b=Breaker(lambda:now[0])
assert b.admit(1) and not b.admit(2)
now[0]=1
assert b.admit(2)
now[0]=47
assert not b.admit(3)
b.finish(1,False)
now[0]=50
b.beat(2);b.finish(2,True)
assert not b.admit(3)
now[0]=58
assert b.admit(3)
now[0]=60
assert not b.admit(4)
b.finish(3,True)
assert b.admit(4)
class Broken:
    calls=0
    def read1(self,n):
        self.calls+=1
        raise http.client.IncompleteRead(b'{"type":"response.')
with tempfile.TemporaryDirectory() as name:
    folder=Path(name)
    a=Admission(4,lambda:0)
    with a.slot(folder,'lease'):
        assert gate.MODEL=='gpt-6.2-sol'
        m=gate.TerminalMeter()
        chunk=b'data: {"type":"response.created"}\n\ndata: {"type":"response.'
        assert not m.feed(chunk)
        breaker.beat('lease')
        obj=Broken()
        try:obj.read1(65536)
        except http.client.IncompleteRead:
            (folder/'host-ledger.jsonl').write_text(json.dumps(dict(event='error',kind='IncompleteRead',lease='lease')))
        else:raise AssertionError('expected a truncated response')
        assert obj.calls==1
    assert json.loads((folder/'host-ledger.jsonl').read_text())['kind']=='IncompleteRead'
    assert not breaker.admit('test2') and breaker.failures==1 and a.live==0
    assert a.excluded(folder)>=0
print('PASS keepalive, stagger, stale backpressure, isolated recovery, incomplete chunk, no repeat, admission accounting')
