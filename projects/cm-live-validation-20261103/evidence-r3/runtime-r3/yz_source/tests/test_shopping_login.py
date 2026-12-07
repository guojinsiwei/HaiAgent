"""Real Chromium and HTTP fixture: authenticate once, verify read-only state."""
import json,tempfile,threading,time,unittest
from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
from pathlib import Path
from integrations.webarena_verified.shopping_login import wait_for_shopping_login

class ShoppingLoginTests(unittest.TestCase):
    def setUp(self):
        try:from playwright.sync_api import sync_playwright
        except ImportError:self.skipTest('Playwright not available in this runtime')
        self.playwright=sync_playwright().start();self.addCleanup(self.playwright.stop)
        if not Path(self.playwright.chromium.executable_path).exists():self.skipTest('Chromium not installed in this runtime')
        self.browser=self.playwright.chromium.launch(headless=True,args=['--no-sandbox','--disable-gpu'])
        self.addCleanup(self.browser.close);self.context=self.browser.new_context();self.page=self.context.new_page()
        self.posts=0;self.gets=0;self.reject=False;self.transient=0;owner=self
        class Handler(BaseHTTPRequestHandler):
            def log_message(self,*a):pass
            def send(self,status,body='',headers=()):
                self.send_response(status)
                self.send_header('Content-Type','text/html; charset=utf-8')
                self.send_header('Content-Length',str(len(body.encode())))
                for k,v in headers:self.send_header(k,v)
                self.end_headers();self.wfile.write(body.encode())
            def do_POST(self):
                self.rfile.read(int(self.headers.get('Content-Length',0)));owner.posts+=1
                time.sleep(.1)
                # The site keeps the login URL even after establishing a session.
                self.send(303,headers=[('Set-Cookie','session=fixture; Path=/'),('Location','/customer/account/login/')])
            def do_GET(self):
                if self.path=='/customer/account/':
                    owner.gets+=1
                    if owner.transient:
                        owner.transient-=1;self.send(503,'Warming');return
                    if 'session=fixture' in self.headers.get('Cookie',''):
                        self.send(200,'<h1>My Account</h1>'+('' if owner.reject else '<a href="/customer/account/logout/">Sign Out</a>'));return
                self.send(200,'<form method="post" action="/session"><button>Sign In</button></form>')
        self.server=ThreadingHTTPServer(('127.0.0.1',0),Handler);self.addCleanup(self.server.server_close);self.addCleanup(self.server.shutdown)
        threading.Thread(target=self.server.serve_forever,daemon=True).start();self.url='http://127.0.0.1:'+str(self.server.server_port)
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
    def login(self):
        self.page.goto(self.url+'/customer/account/login/');self.page.get_by_role('button',name='Sign In').click(no_wait_after=True)
    def check(self,timeout=3):
        wait_for_shopping_login(self.page,self.context,self.url,self.tmp.name,timeout=timeout,poll_interval=.02)
    def test_session_is_confirmed_when_url_never_leaves_login(self):
        self.login();self.check()
        self.assertEqual(self.posts,1);self.assertTrue(json.loads(Path(self.tmp.name,'shopping-login.json').read_text())['authenticated'])
        self.assertTrue(Path(self.tmp.name,'shopping-login-confirmed.png').exists())
    def test_transient_account_get_failure_does_not_repeat_login_post(self):
        self.transient=2;self.login();self.check()
        self.assertEqual(self.posts,1);self.assertGreaterEqual(self.gets,3)
    def test_public_account_heading_does_not_falsely_authenticate(self):
        self.reject=True;self.login()
        with self.assertRaisesRegex(TimeoutError,'not confirmed'):self.check(timeout=.4)
        self.assertEqual(self.posts,1);self.assertFalse(json.loads(Path(self.tmp.name,'shopping-login.json').read_text())['authenticated'])

if __name__=='__main__':unittest.main()
