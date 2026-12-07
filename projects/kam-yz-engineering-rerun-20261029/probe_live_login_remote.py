"""Zero-inference replay of setup on task 147's owned failed site."""
from pathlib import Path
import json,time,sys
import docker,requests
N=Path('/data/share/lizh639/kam-yz-engineering-rerun-20261029');OUT=N/'history/login-probe-147-live';OUT.mkdir(exist_ok=True)
source='''import json,sys,time
from pathlib import Path
from urllib.parse import urlsplit
sys.path[:0]=['/opt/harness','/campaign/SUZ']
from playwright.sync_api import Browser, Page, TimeoutError as PlaywrightTimeout
from web_worker import VerifiedBrowser
events=[];original=Browser.new_context
original_wait=Page.wait_for_url
def wait(self,url,**kw):
    deadline=time.monotonic()+kw.pop('timeout',300000)/1000
    while time.monotonic()<deadline:
        try:return original_wait(self,url,timeout=min(5000,max(1,(deadline-time.monotonic())*1000)),**kw)
        except PlaywrightTimeout:
            snapshot=dict(path=urlsplit(self.url).path,alerts=self.locator('[role=alert],.message-error,.message-success').all_text_contents(),events=events[-20:])
            Path('/output/progress.json').write_text(json.dumps(snapshot,indent=2))
    raise PlaywrightTimeout('Diagnostic login navigation deadline exceeded')
Page.wait_for_url=wait

def context(self,*a,**kw):
    ctx=original(self,*a,**kw)
    def page_created(page):
        def response(r):
            p=urlsplit(r.url)
            if p.hostname=='shopping':events.append(dict(event='response',path=p.path,status=r.status,method=r.request.method))
        page.on('response',response)
    ctx.on('page',page_created);return ctx
Browser.new_context=context
out=Path('/output');spec=json.loads(Path('/spec.json').read_text());env=VerifiedBrowser(spec,out)
receipt=dict(passed=False,model_calls=0,started=time.time())
try:
    obs=env.reset();receipt['passed']=bool(obs.get('screenshot'))
except Exception as exc:
    receipt['error']=type(exc).__name__+': '+str(exc)[:900]
finally:
    pages=[]
    if getattr(env,'browser',None):
        for ctx in env.browser.contexts:
            for page in ctx.pages:
                try:
                    entry=dict(path=urlsplit(page.url).path,title=page.title(),alerts=page.locator('[role=alert],.message-error,.message-success').all_text_contents())
                    page.screenshot(path=str(out/('page-'+str(len(pages))+'.png')));pages.append(entry)
                except Exception as exc:pages.append(dict(error=type(exc).__name__))
    receipt.update(pages=pages,events=events[-100:],finished=time.time())
    (out/'receipt.json').write_text(json.dumps(receipt,indent=2))
    try:env.close()
    except Exception:pass
print(json.dumps(receipt))
'''
(OUT/'probe.py').write_text(source)
client=docker.from_env(timeout=1800)
dep=json.loads((N/'environments/webarena_verified/runs/suz/96/deployment.json').read_text())
site=client.containers.get(dep['site_container_ids'][0]);site.reload()
assert site.labels.get('experiment')==N.name and site.labels.get('owner')=='lizh639' and site.status=='running'
network=client.networks.get(dep['network_id'])
try:
    result=client.containers.run('suz-web-ocr-cpu:20261028',['python','-u','/probe.py'],name='yz-live-login-probe-147-20261030',remove=True,network=network.name,runtime='runc',mem_limit='2g',nano_cpus=2_000_000_000,
        labels={'owner':'lizh639','experiment':N.name,'purpose':'zero-inference-login-probe'},
        environment={'CUDA_VISIBLE_DEVICES':'','NVIDIA_VISIBLE_DEVICES':'void','DISPLAY':':99'},
        volumes={str(N/'environments/webarena_verified/harness'):{'bind':'/opt/harness','mode':'ro'},str(N/'SUZ'):{'bind':'/campaign/SUZ','mode':'ro'},str(OUT):{'bind':'/output','mode':'rw'},str(OUT/'probe.py'):{'bind':'/probe.py','mode':'ro'},str(N/'environments/webarena_verified/runs/suz/147/agent-input.json'):{'bind':'/spec.json','mode':'ro'}})
    (OUT/'container.log').write_bytes(result)
finally:pass  # The active task owns this site; leave it running.
print((OUT/'receipt.json').read_text())
