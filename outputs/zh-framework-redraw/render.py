from pathlib import Path
from http.server import ThreadingHTTPServer,SimpleHTTPRequestHandler
from functools import partial
from threading import Thread
from playwright.sync_api import sync_playwright
B=Path(__file__).resolve().parent
class Quiet(SimpleHTTPRequestHandler):
 def log_message(self,*a):pass
server=ThreadingHTTPServer(('127.0.0.1',0),partial(Quiet,directory=str(B.parent)))
Thread(target=server.serve_forever,daemon=True).start();url=f'http://127.0.0.1:{server.server_port}/'
with sync_playwright() as p:
 browser=p.chromium.launch(channel='chrome',headless=True)
 page=browser.new_page(viewport={'width':2250,'height':1100},device_scale_factor=1.5)
 for f in sorted(B.glob('*.drawio')):
  page.goto(url+'yz-five-overviews/.renderer/index.html');page.wait_for_function('window.rendererReady===true')
  svg=page.evaluate('xml=>window.renderDrawio(xml)',f.read_text(encoding='utf-8'));f.with_suffix('.svg').write_text(svg,encoding='utf-8')
  page.locator('svg').screenshot(path=str(f.with_suffix('.png')))
  print(f.name,flush=True)
 browser.close()
server.shutdown()
