"""Dedicated pre-stager for the missing official Harbor grader assets.

Run on surf3; this module is NOT used by the solver or the grader. Only the
disposable download container has network access. Its only writable path is
the new grader cache. Neither file contents nor benchmark answers are logged.
"""
from pathlib import Path
import json, os, subprocess as sp, sys, hashlib
HERE=Path(__file__).resolve().parent
REV='86723674f04e4209ac479d0fb75d9d9f44b4377e'
MISSING=('pytest-dev__pytest-5809','pytest-dev__pytest-8399','pytest-dev__pytest-6197',
         'pytest-dev__pytest-7324','pydata__xarray-7393','pydata__xarray-4695')

def download():
    import urllib.request, shutil, time
    class NoRedirect(urllib.request.HTTPRedirectHandler):
        def redirect_request(self,*args,**kw):
            raise RuntimeError('unexpected redirect')
    opener=urllib.request.build_opener(urllib.request.ProxyHandler({}), NoRedirect)
    root=Path('/cache')
    os.umask(0o077)
    for task in MISSING:
        endpoint='https://raw.githubusercontent.com/laude-institute/harbor-datasets/'+REV+'/datasets/swebench-verified/'+task+'/'
        folder=root/task
        if (folder/'tests').is_dir():
            print(task,'present',flush=True)
            continue
        scratch=folder/'staging'
        scratch.mkdir(parents=True,exist_ok=True)
        for name in ['test.sh','config.json']:
            for attempt in range(3):
                try:
                    with opener.open(endpoint+'tests/'+name,timeout=30) as response:
                        if response.status!=200:raise RuntimeError('bad status')
                        stage=scratch/name
                        with stage.open('wb') as dest:shutil.copyfileobj(response,dest)
                        length=response.headers.get('Content-Length')
                        if stage.stat().st_size<=0 or (length and int(length)!=stage.stat().st_size):
                            raise RuntimeError('incomplete download')
                    break
                except Exception as exc:
                    if attempt==2:raise RuntimeError(task+' '+type(exc).__name__) from None
                    time.sleep(1+attempt)
        scratch.rename(folder/'tests')
        print(task,'staged',flush=True)

def stage():
    os.umask(0o077)
    registry=HERE.parents[1]/'swev-fourway-25-1207-data'/'registry-swebench-verified.json'
    regs={r['name']:r for r in json.loads(registry.read_bytes())['tasks']}
    for task in MISSING:
        r=regs[task]
        assert r['git_url']=='https://github.com/laude-institute/harbor-datasets.git' and r['git_commit_id']==REV
        assert r['path']=='datasets/swebench-verified/'+task
    cache=HERE/'harbor'
    cache.mkdir(mode=0o700,exist_ok=True)
    assert cache.resolve()==cache
    cmd=['docker','run','--rm','-i','--pull','never','--read-only','--cap-drop','ALL',
         '--security-opt=no-new-privileges','--memory','192m','--cpus','0.25','--pids-limit','16',
         '--user',str(os.getuid())+':'+str(os.getgid()),
         '--mount','type=bind,source='+str(cache)+',target=/cache',
         'python:3.12-slim','python','-B','-I','-','fetch']
    sp.run(cmd,check=True,timeout=1400,input=Path(__file__).read_bytes())

if __name__=='__main__':
    if sys.argv[1:]==['fetch']:download()
    elif not sys.argv[1:]:stage()

