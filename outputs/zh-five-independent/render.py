from pathlib import Path
from http.server import ThreadingHTTPServer,SimpleHTTPRequestHandler
from functools import partial
from threading import Thread
from playwright.sync_api import sync_playwright
import json
B=Path(__file__).resolve().parent
class Quiet(SimpleHTTPRequestHandler):
 def log_message(self,*a):pass
server=ThreadingHTTPServer(('127.0.0.1',0),partial(Quiet,directory=str(B.parent)))
Thread(target=server.serve_forever,daemon=True).start();url=f'http://127.0.0.1:{server.server_port}/'
with sync_playwright() as p:
 browser=p.chromium.launch(channel='chrome',headless=True)
 page=browser.new_page(viewport={'width':2300,'height':1300},device_scale_factor=1)
 for file in sorted(B.glob('0[2-5]*/*')):
  if file.suffix not in ('.drawio','.excalidraw'):continue
  page.goto(url+'yz-five-overviews/.renderer/index.html');page.wait_for_function('window.rendererReady===true')
  if file.suffix=='.drawio':svg=page.evaluate('xml=>window.renderDrawio(xml)',file.read_text(encoding='utf-8'))
  else:
   svg=page.evaluate('data=>window.renderExcalidraw(data)',json.loads(file.read_text(encoding='utf-8')))
   file.write_text(json.dumps(page.evaluate('window.nativeData'),indent=2),encoding='utf-8')
  file.with_suffix('.svg').write_text(svg,encoding='utf-8')
 for file in sorted(B.glob('0[2-5]*/*.svg')):
  page.goto(url+'zh-five-independent/'+file.relative_to(B).as_posix())
  page.locator('svg').screenshot(path=str(file.with_suffix('.png')));print(file.name,flush=True)
 browser.close()
server.shutdown()
