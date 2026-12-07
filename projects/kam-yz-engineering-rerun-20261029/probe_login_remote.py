"""Zero-inference replay of setup on task 147's owned failed site."""
from pathlib import Path
import json,time,sys
import docker,requests
N=Path('/data/share/lizh639/kam-yz-engineering-rerun-20261029');OUT=N/'history/login-probe-147';OUT.mkdir(exist_ok=True)
source='''import json,sys,time
from pathlib import Path
from urllib.parse import urlsplit
sys.path[:0]=['/opt/harness','/campaign/SUZ']
from playwright.sync_api import Browser
from web_worker import VerifiedBrowser
events=[];original=Browser.new_context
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
sys.path.insert(0,str(N/'environments/webarena_verified'))
from runtime_guard import startup_slot
slot=startup_slot('zero-inference-shopping-login-probe');slot.__enter__()
provision=json.loads((N/'environments/webarena_verified/sites/shopping.json').read_text())
labels={'owner':'lizh639','experiment':N.name,'purpose':'zero-inference-login-probe'}
network=client.networks.create('yz-login-probe-net-147-20261030',labels=labels)
site=client.containers.create(provision['image_id'],name='yz-login-probe-site-147-20261030',detach=True,runtime='runc',labels=labels,
    mem_limit='8g',nano_cpus=2_000_000_000,environment={'WA_ENV_CTRL_EXTERNAL_SITE_URL':'http://shopping','CUDA_VISIBLE_DEVICES':'','NVIDIA_VISIBLE_DEVICES':'void'},
    volumes=provision.get('volumes',{}),ports={str(provision['container_port'])+'/tcp':('127.0.0.1',None),str(provision['control_port'])+'/tcp':('127.0.0.1',None)})
network.connect(site,aliases=['shopping']);site.start();site.reload()
port=site.attrs['NetworkSettings']['Ports']['80/tcp'][0]['HostPort']
ctrl=site.attrs['NetworkSettings']['Ports'][str(provision['control_port'])+'/tcp'][0]['HostPort']
for _ in range(120):
    try:
        r=requests.get('http://127.0.0.1:'+ctrl+'/status',timeout=8)
        if r.ok and r.json().get('success'):break
    except (requests.RequestException,ValueError):pass
    time.sleep(3)
init=site.exec_run(['/usr/local/bin/env-ctrl','init','--base-url','http://shopping'],demux=True)
assert init.exit_code==0,'Official site initialization failed'
for _ in range(120):
    try:
        if requests.get('http://127.0.0.1:'+port+'/customer/account/login/',headers={'Host':'shopping'},timeout=20).status_code==200:break
    except requests.RequestException:pass
    time.sleep(3)
else:raise RuntimeError('Owned site did not become ready')
try:
    slot.__exit__(None,None,None)
    result=client.containers.run('suz-web-ocr-cpu:20261028',['python','-u','/probe.py'],name='yz-login-probe-147-20261030',remove=True,network=network.name,runtime='runc',mem_limit='2g',nano_cpus=2_000_000_000,
        labels={'owner':'lizh639','experiment':N.name,'purpose':'zero-inference-login-probe'},
        environment={'CUDA_VISIBLE_DEVICES':'','NVIDIA_VISIBLE_DEVICES':'void','DISPLAY':':99'},
        volumes={str(N/'environments/webarena_verified/harness'):{'bind':'/opt/harness','mode':'ro'},str(N/'SUZ'):{'bind':'/campaign/SUZ','mode':'ro'},str(OUT):{'bind':'/output','mode':'rw'},str(OUT/'probe.py'):{'bind':'/probe.py','mode':'ro'},str(N/'environments/webarena_verified/runs/suz/147/agent-input.json'):{'bind':'/spec.json','mode':'ro'}})
    (OUT/'container.log').write_bytes(result)
finally:site.stop(timeout=60)
print((OUT/'receipt.json').read_text())
