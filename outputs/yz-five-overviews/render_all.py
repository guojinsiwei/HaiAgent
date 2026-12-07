from pathlib import Path
from http.server import ThreadingHTTPServer,SimpleHTTPRequestHandler
from functools import partial
from threading import Thread
from playwright.sync_api import sync_playwright
import json
B=Path(__file__).resolve().parent
print('renderer imported',flush=True)
class Quiet(SimpleHTTPRequestHandler):
 def log_message(self,*a):pass
server=ThreadingHTTPServer(('127.0.0.1',0),partial(Quiet,directory=str(B)))
Thread(target=server.serve_forever,daemon=True).start()
url=f'http://127.0.0.1:{server.server_port}/'
with sync_playwright() as p:
 print('launching Chrome',flush=True)
 browser=p.chromium.launch(channel='chrome',headless=True)
 print('Chrome ready',flush=True)
 page=browser.new_page(viewport={'width':1700,'height':1100},device_scale_factor=1)
 page.on('pageerror',lambda err:print('PAGE ERROR',err,flush=True))
 page.goto(url+'.renderer/index.html');print('renderer page loaded',flush=True);page.wait_for_function('window.rendererReady===true')
 draw=B/'03-drawio/YZ-Drawio.drawio'
 svg=page.evaluate('xml=>window.renderDrawio(xml)',draw.read_text(encoding='utf-8'))
 draw.with_suffix('.svg').write_text(svg,encoding='utf-8')
 ex=B/'04-excalidraw/YZ-Excalidraw.excalidraw'
 if ex.exists():
  page.goto(url+'.renderer/index.html');page.wait_for_function('window.rendererReady===true')
  svg=page.evaluate('data=>window.renderExcalidraw(data)',json.loads(ex.read_text(encoding='utf-8')))
  ex.with_suffix('.svg').write_text(svg,encoding='utf-8')
  ex.write_text(json.dumps(page.evaluate('window.nativeData'),indent=2),encoding='utf-8')
 for file in sorted(B.glob('*/*.svg')):
  page.goto(url+file.relative_to(B).as_posix());page.locator('svg').screenshot(path=str(file.with_suffix('.png')))
  print(file.name)
 browser.close()
server.shutdown()
