"""Rendered Chromium fixture tests. DOM assertions here are test oracles only."""
import argparse,json,sys,time
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from playwright.sync_api import sync_playwright
from python.gui_sync import ObservationGate

class BrowserFixture:
    def __init__(self,page):self.page=page;self.actions=[]
    def get_screenshot(self):return self.page.screenshot(type='png')
    def step(self,action,pause=0):
        self.actions.append(action)
        if action=='start':self.page.mouse.click(80,35)
        if pause:time.sleep(pause)
        return {'screenshot':self.get_screenshot()},0,False,{}

def main():
    p=argparse.ArgumentParser();p.add_argument('--output',required=True);args=p.parse_args()
    out=Path(args.output);out.mkdir(parents=True,exist_ok=True);results=[]
    with sync_playwright() as pw:
        browser=pw.chromium.launch(headless=True,args=['--no-sandbox','--disable-gpu','--disable-dev-shm-usage'])
        page=browser.new_page(viewport={'width':1000,'height':650})
        for name,delay,content,waitmax in [
            ('delayed_page',1400,'Document ready',5),
            ('permission_popup',900,'<div>This website wants to access your camera</div><button onclick="window.granted++">Allow</button><button>Block</button>',5),
            ('continuous_loading',90000,'Document ready',2)]:
            page.set_content('''<style>body{font:28px Arial;background:#ddd}button{font:28px Arial;margin:10px}
            #result{background:white;border:2px solid black;margin:60px;padding:45px}</style>
            <button id=start>Start</button><div id=result>Initial view</div><script>window.granted=0;
            document.getElementById('start').onclick=()=>{document.getElementById('result').innerHTML='Loading...';
            setTimeout(()=>{document.getElementById('result').innerHTML=CONTENT;},DELAY);};</script>'''.replace('CONTENT',json.dumps(content)).replace('DELAY',str(delay)))
            env=BrowserFixture(page);before=env.get_screenshot()
            gate=ObservationGate({'gui_sync':{'enabled':True,'max_wait':waitmax,
                'unchanged_grace':min(2.4,waitmax),'ocr':{'executable':'/usr/bin/tesseract','languages':'eng'}}},out/name)
            obs,*_=gate.step(env,'start',{'screenshot':before})
            (out/(name+'.png')).write_bytes(obs['screenshot'])
            meta=obs['observation_sync']
            if name=='continuous_loading':ok=not meta['visual_stable'] and meta['loading_hint']
            elif name=='permission_popup':ok=any(x['kind']=='permission_request' for x in meta['interruptions']) and page.evaluate('window.granted')==0
            else:ok=meta['visual_stable'] and page.locator('#result').inner_text()=='Document ready' and not meta['loading_hint']
            ok=ok and env.actions==['start']
            results.append({'case':name,'passed':ok,'metadata':meta,'action_count':len(env.actions)})
        browser.close()
    report={'passed':all(r['passed'] for r in results),'model_calls':0,'gpu_used':False,'cases':results}
    (out/'browser-preflight.json').write_text(json.dumps(report,indent=2))
    print(json.dumps({'passed':report['passed'],'cases':[(r['case'],r['passed'],r['metadata']['elapsed_seconds']) for r in results]}))
    if not report['passed']:raise SystemExit(1)
if __name__=='__main__':main()
