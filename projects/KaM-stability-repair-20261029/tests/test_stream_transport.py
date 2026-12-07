import importlib.util,io,json,os,sys,tempfile,threading,time,unittest
from pathlib import Path
from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
from unittest.mock import patch
HERE=Path(__file__).resolve().parents[1]/"python"
spec=importlib.util.spec_from_file_location('r20lib',HERE/'__init__.py',submodule_search_locations=[str(HERE)])
pkg=importlib.util.module_from_spec(spec);sys.modules['r20lib']=pkg;spec.loader.exec_module(pkg)
from r20lib.curl_transport import open_completion,quote
from r20lib.streaming import read_completion
from r20lib.runtime import MeteredClient,RunStop

class Handler(BaseHTTPRequestHandler):
    protocol_version='HTTP/1.1';received=[]
    def log_message(self,*a):pass
    def do_POST(self):
        body=self.rfile.read(int(self.headers['Content-Length']));self.received.append((dict(self.headers),json.loads(body)))
        if self.path=='/slow-first':time.sleep(.5)
        if self.path=='/error':
            data=b'{"error":{"type":"upstream_error","code":"1210"}}';self.send_response(400);self.send_header('Content-Length',str(len(data)));self.end_headers();self.wfile.write(data);return
        if self.path=='/disconnect':self.connection.shutdown(2);self.connection.close();return
        self.send_response(200);self.send_header('Content-Type','text/event-stream');self.send_header('Transfer-Encoding','chunked');self.end_headers()
        def put(data):
            self.wfile.write(f'{len(data):X}\r\n'.encode()+data+b'\r\n');self.wfile.flush()
        put(b': heartbeat\n\n');time.sleep(.1)
        if self.path=='/idle':time.sleep(.5)
        if self.path=='/partial':
            put(b'data: {"choices":[{"index":0,"delta":{"content":"DO NOT EXECUTE"}}]}\n\n')
            self.connection.shutdown(2);self.connection.close();return
        chunks=[{'choices':[{'index':0,'delta':{'reasoning_content':'thinking'},'finish_reason':None}]},
                {'choices':[{'index':0,'delta':{'content':'safe content'},'finish_reason':'stop'}]},
                {'choices':[],'usage':{'prompt_tokens':10,'completion_tokens':12}}]
        for chunk in chunks:put(('data: '+json.dumps(chunk)+'\n\n').encode())
        put(b'data: [DONE]\n\n');self.wfile.write(b'0\r\n\r\n');self.wfile.flush()

class Tests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server=ThreadingHTTPServer(('127.0.0.1',0),Handler);cls.thread=threading.Thread(target=cls.server.serve_forever,daemon=True);cls.thread.start();cls.url='http://127.0.0.1:'+str(cls.server.server_port)
    @classmethod
    def tearDownClass(cls):cls.server.shutdown();cls.server.server_close();cls.thread.join()
    def test_real_streamed_post_body_and_heartbeat(self):
        events=[];payload={'model':'synthetic','messages':[{'content':'中文 "quotes" \\ newline\n'}],'stream':True}
        with open_completion(self.url+'/ok',payload,{'Authorization':'Bearer synthetic-test-only'},5,lambda *e:events.append(e)) as r:
            reply=read_completion(r,time.monotonic()+10)
        self.assertEqual(reply['choices'][0]['message']['content'],'safe content');self.assertEqual(reply['usage']['completion_tokens'],12)
        h,p=Handler.received[-1];self.assertEqual(p,payload);self.assertEqual(h['Accept'],'text/event-stream');self.assertTrue(any(e[0]=='first_body_line' for e in events))
    def test_http_error_is_not_hidden(self):
        import urllib.error
        with self.assertRaises(urllib.error.HTTPError) as raised:
            with open_completion(self.url+'/error',{}, {},5):pass
        self.assertEqual(raised.exception.code,400);self.assertIn(b'1210',raised.exception.read())

    def test_real_curl_first_response_and_idle_watchdogs(self):
        from r20lib.curl_transport import TransportError
        with self.assertRaises(TransportError) as raised:
            with open_completion(self.url+'/slow-first',{}, {},5,first_response_timeout=.2) as r:r.read()
        self.assertEqual(raised.exception.detail['category'],'first_response_timeout')
        with self.assertRaises(TransportError) as raised:
            with open_completion(self.url+'/idle',{}, {},5,idle_timeout=.2) as r:r.read()
        self.assertEqual(raised.exception.detail['category'],'stream_idle_timeout')
        with open_completion(self.url+'/slow-first',{}, {},5,first_response_timeout=3,idle_timeout=1) as r:
            self.assertEqual(read_completion(r,time.monotonic()+5)['choices'][0]['message']['content'],'safe content')
    def test_no_implicit_post_replay_after_disconnect(self):
        before=len(Handler.received)
        with self.assertRaises(OSError):
            with open_completion(self.url+'/disconnect',{}, {},5):pass
        self.assertEqual(len(Handler.received)-before,1)
    def test_partial_action_is_rejected_and_reservation_retained(self):
        cfg=dict(allow_live=False,budget_cny=8,input_cny_per_million=.8,output_cny_per_million=2.8,max_requests=100,max_input_tokens=1000,max_output_tokens=100,bounded_response_recovery=False)
        def send(payload):
            with open_completion(self.url+'/partial',payload,{},5) as r:return read_completion(r,time.monotonic()+10)
        with tempfile.TemporaryDirectory() as d:
            c=MeteredClient(cfg,d,sender=send)
            with self.assertRaises((OSError,ValueError,RunStop)):c.complete('solver',{})
            self.assertEqual(len(c.calls),1);self.assertEqual(c.calls[1]['status'],'reserved')
    def test_credentials_do_not_enter_process_arguments(self):
        import subprocess
        original=subprocess.Popen;calls=[]
        def start(args,**kwargs):calls.append(args);return original(args,**kwargs)
        with patch('r20lib.curl_transport.subprocess.Popen',start):
            with open_completion(self.url+'/ok',{}, {'Authorization':'Bearer synthetic-test-only'},5) as r:read_completion(r,time.monotonic()+10)
        self.assertEqual(calls,[['/usr/bin/curl','--config','-']])

    def test_large_image_payloads_do_not_enter_config_line(self):
        import hashlib
        for size in [200000,1000000,4000000,12000000]:
            payload={'model':'offline','messages':[{'content':'X'*size+'中文'}]}
            with open_completion(self.url+'/ok',payload,{},15) as r:
                self.assertEqual(read_completion(r,time.monotonic()+20)['choices'][0]['message']['content'],'safe content')
            self.assertEqual(Handler.received[-1][1],payload)
            Handler.received.clear()

    def test_twenty_consecutive_image_requests(self):
        fd_before=len(list(Path('/proc/self/fd').iterdir()))
        for i in range(20):
            payload={'messages':[{'content':'X'*700000}], 'index':i}
            with open_completion(self.url+'/ok',payload,{},10) as r:
                reply=read_completion(r,time.monotonic()+15)
            self.assertEqual(Handler.received[-1][1],payload)
            self.assertEqual(reply['usage']['completion_tokens'],12)
            Handler.received.clear()
        # Server threads may briefly retain an accepted connection; transport
        # must not accumulate one anonymous payload fd per request.
        time.sleep(.1)
        self.assertLessEqual(len(list(Path('/proc/self/fd').iterdir())),fd_before+2)

if __name__=='__main__':unittest.main(verbosity=2)
