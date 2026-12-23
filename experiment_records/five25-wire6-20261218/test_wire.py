import socket,time,json
import wire
from h2.connection import H2Connection
from h2.config import H2Configuration
from h2 import events as E
from unittest.mock import patch
class Loop:
    def __init__(self,broken):
        self.h=H2Connection(config=H2Configuration(client_side=False,header_encoding='utf-8'))
        self.h.initiate_connection()
        self.broken=broken
        self.posts=self.received=0
        self.end=self.idle=False
        self.now=1
    def close(self):pass
    def gettimeout(self):return 355
    def settimeout(self,n):self.limit=n
    def sendall(self,data):
        for e in self.h.receive_data(data):
            if isinstance(e,E.RequestReceived):
                self.posts+=1
                assert dict(e.headers)[':method']=='POST'
            if isinstance(e,E.DataReceived):
                self.received+=len(e.data)
                self.h.acknowledge_received_data(e.flow_controlled_length,1)
            if isinstance(e,E.StreamEnded):
                self.end=True
                self.h.send_headers(1,[(':status','200'),('content-type','text/event-stream'),('x-request-id','offline-1')])
                self.h.send_data(1,b'data: {"type":"response.created"}\n\ndata: {"type":"response.')
            if isinstance(e,E.PingReceived) and self.end and not self.broken:
                self.h.send_data(1,b'completed","response":{"usage":{"input_tokens":5,"output_tokens":2,"total_tokens":7}}}\n\n',end_stream=True)
    def recv(self,n):
        raw=self.h.data_to_send()
        if raw:return raw
        if self.end and self.broken=='drop':return b''
        self.now+=self.limit
        raise socket.timeout()
for failure in [None,'drop','stall']:
    peer=Loop(failure)
    audit=[]
    with patch.object(time,'monotonic',lambda:peer.now):
        c=wire.Link(peer,lambda phase,**d:audit.append(phase))
        assert peer.posts==0 and c.probes==1
        c.request('POST','/v1/responses',b'a'*160000,{'Content-Type':'application/json','Connection':'close'})
        assert c.getresponse().status==200 and c.getheader('X-Request-Id')=='offline-1'
        body=b''
        try:
            while True:
                data=c.read1(17)
                if not data:break
                body+=data
        except (TimeoutError,ConnectionError) as e:
            assert failure
            if failure=='stall':assert isinstance(e,TimeoutError) and 'h2_timeout' in audit
        else:
            assert not failure and c.probes==2
            assert json.loads(body.split(b'data: ')[-1])['response']['usage']['total_tokens']==7
        assert (b'response.completed' in body)==(failure is None)
        try:c.request('POST','/v1/responses',b'x')
        except ValueError:pass
        else:raise AssertionError('duplicate POST permitted')
        assert peer.posts==1 and peer.received==160000
        print('PASS',failure or 'ack then resume',peer.posts,'POST',c.probes,'PING ACK')
