"""Host billing tests. Real local HTTP handlers, synthetic Responses stream, no network."""
import contextlib
import http.client
import json
from pathlib import Path
import socket
import socketserver
import subprocess
from datetime import datetime, timezone
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

from delta2_evo.deployment import gate

RAW=dict(input_tokens=30,output_tokens=4,total_tokens=34,
         input_tokens_details=dict(cached_tokens=10,cache_write_tokens=5))
BILL=dict(input_tokens=15,output_tokens=4,cache_read_input_tokens=10,cache_creation_input_tokens=5)
LEASE='a'*36
REQUEST=dict(model=gate.MODEL,reasoning={'effort':'low'},stream=True,max_output_tokens=1024)

def frame(kind='response.completed',usage=RAW):
    obj=dict(type=kind,response=dict(id='resp',model=gate.MODEL,usage=usage,modelSnapshot='snapshot'))
    return b'data: '+json.dumps(obj).encode()+b'\r\n\r\n'

class GateTests(unittest.TestCase):
    def test_split_sse_mixed_newlines_and_inline_done(self):
        prefix=b'data: {"type":"response.output_text.delta","delta":"data: [DONE]"}\n\n'
        for ending in (b'\r\n',b'\r',b'\n'):
            meter=gate.TerminalMeter()
            data=prefix+b'data: {\r\r: heartbeat\n\n'+frame().replace(b'\r\n',ending)
            receipts=[r for x in data if (r:=meter.feed(bytes([x])))]
            self.assertEqual(len(receipts),1)
            self.assertEqual(receipts[0]['usage'],BILL)
            self.assertEqual(receipts[0]['model_snapshot'],'snapshot')

    def test_eof_and_multiline(self):
        meter=gate.TerminalMeter()
        self.assertIsNone(meter.feed(b'\xef'))
        self.assertIsNone(meter.feed(b'\xbb\xbf'+frame().rstrip().replace(b', "response"',b',\ndata: "response"')))
        self.assertEqual(meter.feed(b'')['usage'],BILL)
        self.assertIsNone(gate.TerminalMeter().feed(b'data: [DONE]\n\n')['usage'])

    def test_disjoint_usage_and_invalid_counters(self):
        self.assertEqual(gate.ledger_usage(dict(RAW,input_tokens=30.0)),BILL)
        for usage in (None,{},dict(RAW,total_tokens=0),dict(RAW,output_tokens=True),
                      dict(RAW,input_tokens_details={'cached_tokens':31}),
                      dict(RAW,input_tokens_details={'cache_write_tokens':-1})):
            self.assertIsNone(gate.ledger_usage(usage))

    def setUp(self):
        self.log=[]
        self.server=SimpleNamespace(seen=set(),pending=set(),metered={},spent=0,offline=False,
            log=lambda event,**meta:self.log.append(dict(event=event,**meta)))
        self.remote=Mock()
        self.upstream=self.remote.getresponse.return_value
        self.upstream.status=200
        self.upstream.getheader.side_effect={'content-type':'text/event-stream','request-id':'req'}.get
        mocks=contextlib.ExitStack()
        self.addCleanup(mocks.close)
        mocks.enter_context(patch.object(gate,'verify',return_value={}))
        mocks.enter_context(patch.object(gate,'connect',return_value=self.remote))
        mocks.enter_context(patch.object(Path,'read_text',return_value='fake-ab40'))

    def post(self,path,body):
        with contextlib.ExitStack() as stack:
            if isinstance(self.server,Path):
                client=stack.enter_context(socket.socket(socket.AF_UNIX,socket.SOCK_STREAM))
                client.connect(str(self.server))
                server=None
            else:
                client,server=map(stack.enter_context,socket.socketpair())
            client.settimeout(3)
            body=json.dumps(body).encode()
            client.sendall(f'POST {path} HTTP/1.0\r\nX-Lease: {LEASE}\r\nContent-Length: {len(body)}\r\n\r\n'.encode()+body)
            if server is not None:
                gate.Handler(server,None,self.server)
                server.close()
            with http.client.HTTPResponse(client) as r:
                r.begin()
                return r.status,r.read()

    def settle(self,usage=BILL):
        return self.post('/settle',dict(lease=LEASE,usage=usage))[0]

    def test_terminal_without_done_and_idempotent_ack(self):
        first=b'data: {"type":"response.output_text.delta","delta":"data: [DONE]"}\n\n'
        self.upstream.read1.side_effect=[first,frame(),TimeoutError()]
        self.assertEqual(self.post('/model',REQUEST),(200,first+frame()))
        self.assertEqual(self.upstream.read1.call_count,2)
        self.assertEqual(self.log[-1]['request_id'],'req')
        self.assertEqual(self.settle(dict(BILL,input_tokens=3)),409)
        self.assertIn(LEASE,self.server.pending)
        self.assertEqual([self.settle(),self.settle()],[200,200])
        self.assertEqual(self.settle(dict(BILL,output_tokens=1)),409)
        self.assertEqual(self.server.spent,30*3+4*15)
        self.assertEqual([x['event'] for x in self.log],['reserved','headers','terminal','settled'])
        self.assertFalse(self.server.pending)
        with self.assertRaises(http.client.RemoteDisconnected):
            self.post('/model',REQUEST)
        self.remote.request.assert_called_once()

    def test_disconnect_never_reposts_or_bills_unknown(self):
        self.upstream.read1.side_effect=[b'data: {',ConnectionResetError()]
        self.post('/model',REQUEST)
        self.assertEqual(self.log[-1]['kind'],'ConnectionResetError')
        self.assertEqual(self.log[-1]['lease'],LEASE)
        self.assertEqual(self.settle(),409)
        self.assertIn(LEASE,self.server.pending)
        self.assertEqual(self.server.spent,0)
        self.remote.request.assert_called_once()

    @unittest.skipUnless(hasattr(socketserver,'UnixStreamServer'),'Unix deploy only')
    def test_real_worker_and_gate_one_bad_stream_one_lost_ack(self):
        def reply(args):
            item=dict(type='function_call',name='fake',id='fc',call_id='c',arguments=args)
            frames=[dict(type='response.output_item.done',item=item,output_index=0),
                    dict(type='response.completed',response=dict(status='completed',id='resp'+str(len(args)),
                         model=gate.MODEL,usage=RAW,output=[item]))]
            return b''.join(b'data: '+json.dumps(f).encode()+b'\n\n' for f in frames)
        self.upstream.read1.side_effect=[reply('{"discard":'),reply('{}')]
        gate.verify.return_value=dict(utc=datetime.now(timezone.utc).isoformat(),endpoint=gate.ENDPOINT,
            peer=gate.PEER,host=gate.HOST,tls='TLSv1.3',http_head=404,fallback=False,
            origins=[dict(country='GB',city='London',source=url) for url in
                     (f'https://ipinfo.io/{gate.PEER}/json', f'https://ipwho.is/{gate.PEER}')])
        with tempfile.TemporaryDirectory() as tmp:
            out=Path(tmp)
            (out/'policy').write_bytes(b'{}')
            with gate.gate({},out/'policy',out) as d:
                subprocess.run(['node',str(Path(__file__).with_name('gate-client.mjs')),str(d),str(out)],
                               check=True,timeout=20)
            self.assertEqual(self.remote.request.call_count,2)
            records=[json.loads(row) for row in (out/'host-ledger.jsonl').read_bytes().splitlines()]
            self.assertEqual([x['event'] for x in records],['reserved','headers','terminal','settled']*2)
            self.assertEqual(records[-1]['spent'],300)

    @unittest.skipUnless(hasattr(socketserver,'UnixStreamServer'),'Unix deploy only')
    def test_failed_without_usage_is_quarantined_on_teardown(self):
        self.upstream.read1.side_effect=[frame('response.failed',None)]
        with tempfile.TemporaryDirectory() as root:
            out=Path(root)
            (out/'policy').write_bytes(b'{}')
            with self.assertRaisesRegex(RuntimeError,'incomplete model ledger'):
                with gate.gate({},out/'policy',out) as d:
                    self.server=d/'gate.sock'
                    self.post('/model',REQUEST)
                    self.assertEqual(self.settle(),409)
            rows=[json.loads(line) for line in (out/'host-ledger.jsonl').read_bytes().splitlines()]
            self.assertEqual(rows[-1]['event'],'reconciliation_required')
            self.assertIsNone(rows[-1]['usage'])
            self.assertEqual(rows[-1]['spent'],0)
            self.remote.request.assert_called_once()
