"""Offline wheelhouse for isolated builds in the Harbor verifier. Does not install or run packages."""
import hashlib,json,os,sys,subprocess as sp
from pathlib import Path
from urllib.request import build_opener,ProxyHandler,HTTPRedirectHandler
from urllib.parse import urlparse

WANTED={'setuptools':['62.6.0','68.0.0'],'wheel':['0.37.1','0.44.0'],
        'setuptools-scm':['7.1.0'],'setuptools-scm-git-archive':['1.4'],
        'packaging':['24.1'],'typing-extensions':['4.12.2'],'tomli':['2.2.1']}
class Strict(HTTPRedirectHandler):
    def redirect_request(self,*a,**kw):raise ValueError('unexpected redirect')
def fetch():
    os.umask(0o077)
    remote=build_opener(ProxyHandler({}),Strict)
    catalog={}
    for pkg,versions in WANTED.items():
        for version in versions:
            url=f'https://pypi.org/pypi/{pkg}/{version}/json'
            meta=json.load(remote.open(url,timeout=40))
            choices=[u for u in meta['urls'] if u['filename'].endswith('-none-any.whl') and not u['yanked']]
            wheel,=choices
            fn=wheel['filename']
            loc=urlparse(wheel['url'])
            if loc.scheme!='https' or loc.netloc!='files.pythonhosted.org' or fn!=Path(fn).name:raise ValueError(pkg)
            digest=wheel['digests']['sha256']
            catalog[fn]=digest
            dst=Path('/cache')/fn
            if dst.exists():
                if hashlib.sha256(dst.read_bytes()).hexdigest()!=digest:raise ValueError('wheel drift')
                continue
            data=remote.open(wheel['url'],timeout=60).read()
            if hashlib.sha256(data).hexdigest()!=digest:raise ValueError('wheel digest')
            dst.write_bytes(data)
            print(fn,flush=True)
    Path('/cache/lock.json').write_text(json.dumps(catalog,indent=2))
if __name__=='__main__':
    if sys.argv[1:]==['fetch']:fetch()
    else:
        root=Path(__file__).resolve().parent/'wheels'
        root.mkdir(mode=0o700,exist_ok=True)
        assert root.resolve()==root
        sp.run(['docker','run','--rm','-i','--pull','never','--read-only','--cap-drop','ALL',
                '--security-opt=no-new-privileges','--memory','192m','--cpus','0.25','--pids-limit','16',
                '--user',str(os.getuid())+':'+str(os.getgid()),
                '--mount','type=bind,source='+str(root)+',target=/cache','python:3.12-slim',
                'python','-B','-I','-','fetch'],input=Path(__file__).read_bytes(),check=True,timeout=900)

