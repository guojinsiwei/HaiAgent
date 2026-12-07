import json,sys,tempfile,threading,time
from pathlib import Path
from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
from playwright.sync_api import sync_playwright
from browser_evidence import RequestDrain,capture_forms

class Handler(BaseHTTPRequestHandler):
    posts=[]
    def log_message(self,*args):pass
    def do_GET(self):
        self.send_response(200);self.send_header('Content-Type','text/html');self.end_headers()
        self.wfile.write(b'''<form id="search"><input name="q"></form><form id="contact-form" action="/contact/index/post"><input name="name"><input name="email"><textarea name="comment"></textarea></form><form id="newsletter"><input name="email"></form>''')
    def do_POST(self):
        self.posts.append(self.path)
        if self.path=='/delayed':time.sleep(2)
        self.send_response(200);self.end_headers();self.wfile.write(b'OK')

out=Path(sys.argv[1]);out.mkdir(parents=True,exist_ok=True)
server=ThreadingHTTPServer(('127.0.0.1',0),Handler);threading.Thread(target=server.serve_forever,daemon=True).start()
url='http://127.0.0.1:'+str(server.server_port)
with sync_playwright() as p:
    browser=p.chromium.launch(headless=True,args=['--no-sandbox','--disable-gpu'])
    for name,comment in [('correct','they promised me a coupon last time'),('incorrect','wrong comment'),('submitted','they promised me a coupon last time')]:
        directory=out/name;directory.mkdir(exist_ok=True)
        (directory/'evidence-config.json').write_text(json.dumps({'form_ids':['contact-form'],'evaluation_only':True}))
        context=browser.new_context(record_har_path=str(directory/'network.har'),record_har_content='embed')
        drain=RequestDrain(context);page=context.new_page();page.goto(url)
        page.locator('#contact-form [name=name]').fill('Emma Lopez');page.locator('#contact-form [name=email]').fill('emma.lopez@gmail.com');page.locator('textarea').fill(comment)
        page.evaluate("() => {fetch('/delayed',{method:'POST'});}")
        receipt=drain.wait(directory,timeout=10,quiet=.2)
        assert receipt['passed'] and receipt['wait_seconds']>=1.5
        if name=='submitted':page.evaluate("async () => {await fetch('/contact/index/post',{method:'POST'});}")
        capture_forms(context,directory);context.close()
        har=json.loads((directory/'network.har').read_text())
        events=[e for e in har['log']['entries'] if e['request']['url'].endswith('/dummy_bin')]
        assert len(events)==1 and events[0]['response']['status']==-1
        assert comment in events[0]['request']['postData']['text'].replace('+',' ') or 'params' in events[0]['request']['postData']
        assert '/dummy_bin' not in Handler.posts
        assert ('/contact/index/post' in Handler.posts)==(name=='submitted')
    browser.close()
server.shutdown()
(out/'browser-tests.json').write_text(json.dumps(dict(passed=True,model_calls=0,real_chromium=True,actual_requests_drained=True,actual_form_values=True,no_application_submit=True)))
print('PASS real Chromium delayed request, HAR event, correct and wrong form values')
