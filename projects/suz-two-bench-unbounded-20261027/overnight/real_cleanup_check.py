"""CPU-only real browser/keyboard test followed by idempotent cleanup."""
import json,os,pathlib,subprocess,sys,time
sys.path[:0]=['/harness','/code'];os.environ['DISPLAY']=':99';os.environ['XDG_SESSION_TYPE']='x11'
from environments import WebEnvironment
from action_bridge import DesktopActions
from playwright.sync_api import sync_playwright
out=pathlib.Path('/out');pathlib.Path.home().joinpath('.Xauthority').touch(exist_ok=True)
env=WebEnvironment({'sites':[]},out)
try:
 env.processes=[subprocess.Popen(['Xvfb',':99','-screen','0','1280x900x24','-nolisten','tcp'])]
 from web_cleanup import start_fluxbox
 time.sleep(1);env.processes.append(start_fluxbox())
 env.playwright=sync_playwright().start()
 env.browser=env.playwright.chromium.launch(headless=False,args=['--no-sandbox','--disable-gpu','--disable-dev-shm-usage','--window-position=0,0','--window-size=1280,900'])
 env.context=env.browser.new_context(no_viewport=True,record_har_path=str(out/'network.har'))
 env.page=env.context.new_page();env.page.set_content('<html><body>CPU deployment check</body></html>');env.page.bring_to_front()
 env.actions=DesktopActions();transport=env.transport_preflight();children=list(env.processes)
 env.close();env.close()
 assert all(p.poll() is not None for p in children),'Owned desktop process remained alive'
 assert (out/'network.har').exists(),'Context did not flush HAR'
 (out/'receipt.json').write_text(json.dumps(dict(passed=True,model_calls=0,cpu_only=True,sequential_gui=transport,cleanup_idempotent=True,all_owned_children_exited=True,har_flushed=True,time=time.time()),indent=2))
finally:env.close()
