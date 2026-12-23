"""Stage the pilot by readiness. Quarantine failed trials without starving independent jobs."""
import time, os, sys, json, fcntl, subprocess as sp
from concurrent.futures import ThreadPoolExecutor, wait, FIRST_COMPLETED
from pathlib import Path
from . import launch
from ..run_job import run_job
from ..datasets.host import evaluate

ROOT=Path.cwd()
S=launch.STUDY
read=lambda p: json.loads(p.read_bytes())
def record(state,**kw):
    d=dict(time=time.time(),state=state,pid=os.getpid(),**kw)
    print(json.dumps(d),flush=True)
    tmp=ROOT/'dispatch.tmp'
    tmp.write_text(json.dumps(d));tmp.replace(ROOT/'dispatch.json')

def image(repo):
    q=sp.run(['docker','image','inspect','-f','{{.Id}}',repo],capture_output=True,text=True)
    return q.stdout.strip() if q.returncode==0 else None

def warm(job):
    t=job['task'].split(':')[1].lower()
    dst='sweb.eval.x86_64.'+t+':latest'
    src='xingyaoww/'+dst.replace('__','_s_')
    # Reattach to an in-progress official download if necessary, never
    # overwrite an existing, different local tag.
    with open(ROOT/'assets'/(t+'.warm.log'),'a') as out:
        for _ in range(720):
            if image(src):break
            if (ROOT/'HOLD').exists():raise RuntimeError('manual hold')
            existing=sp.run(['ps','-C','docker','-o','args='],text=True,capture_output=True)
            if 'docker pull '+src not in existing.stdout.splitlines():break
            time.sleep(10)
        for n in range(3):
            if (ROOT/'HOLD').exists():raise RuntimeError('manual hold')
            if image(src):break
            try:
                if sp.run(['docker','pull',src],stdout=out,stderr=sp.STDOUT,timeout=7200).returncode==0:break
            except sp.TimeoutExpired:pass
            time.sleep(20)
    ident=image(src)
    if not ident:raise RuntimeError('download failed '+src)
    if not image(dst):sp.run(['docker','tag',src,dst],check=True)
    if image(dst)!=ident:raise RuntimeError('unexpected image '+dst)
    return ident

def smoke(job):
    import tempfile
    path=Path(tempfile.mkdtemp(prefix='smoke-swegym-',dir=ROOT))
    def check(spec):
        return launch.solve(job=job,spec=spec,directory=path,evo_policy=S/'policies'/(job['policyId']+'.json'),offline=True)
    evaluate(job,path,path/'env',check,**launch.META)
    print('swegym_preflight_passed',job['task'],path,flush=True)


def install_prep():
    # Ubuntu Git 2.34.1 ignores command-line safe.directory. Only trust the
    # official image checkout inside the isolated, short-lived prep container.
    from ..datasets import host
    original=host.docker
    conf=Path(__file__).with_name('prep.gitconfig').resolve()
    if conf.read_text().split()!=['[safe]','directory','=','/testbed']:
        raise RuntimeError('unexpected preparation config')
    def docker(*args,**kw):
        if args[0]=='run' and args[-2]=='prepare' and '--network' in args and args[args.index('--network')+1]=='none':
            args=('run',*host.bind(conf,'/tmp/.gitconfig'),*args[1:])
        return original(*args,**kw)
    host.docker=docker

def preflight(job,receipt):
    if receipt:
        path=ROOT/receipt
        if path.parent!=ROOT or not path.name.startswith('smoke-swegym-') or path.is_symlink():
            raise ValueError('invalid smoke directory')
        for _ in range(400):
            if (ROOT/'HOLD').exists():raise RuntimeError('manual hold')
            if (path/'official.json').is_file():break
            time.sleep(5)
        data=read(path/'official.json')
        if (data['id']!=job['task'] or data['score'] not in (0,1)
            or not (path/'env/report.json').is_file() or not (path/'host-ledger.jsonl').is_file()):
            raise RuntimeError('invalid offline receipt')
        print('verified offline grade',job['task'],flush=True)
    else:
        smoke(job)

def run(receipt=None):
    import traceback
    from .recovery import retryable
    os.umask(0o077)
    os.environ['PATH']=str(ROOT)+':'+os.environ['PATH']
    launch.install_prebuilt()
    install_prep()
    with open('live.lock','a') as live, open('app_queue.lock','a') as app:
        for lock in (live,app):
            fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        if any((S/'attempts').glob('*/in-flight')):
            raise RuntimeError('in-flight claim')
        with ThreadPoolExecutor(4) as images, ThreadPoolExecutor(4) as workers, ThreadPoolExecutor(1) as check:
            downloads={}
            probe=None
            while True:
                if (ROOT/'HOLD').exists():
                    record('manual_hold');return
                sp.run(['node','delta2_evo/evolution/cli.mjs','delta2_evo/datasets/pilot.json',str(S)],check=True)
                jobs=read(S/'pending.json')
                if not jobs:
                    record('finished',result=read(S/'report.json')['status']);return
                gyms=[j for j in jobs if j['benchmark']=='swegym']
                if gyms and probe is None and receipt:
                    example=next(j for j in gyms if j['task']=='swegym:dask__dask-10750')
                    probe=check.submit(preflight,example,receipt)
                for j in gyms:
                    if j['task'] not in downloads:
                        downloads[j['task']]=images.submit(warm,j)
                if gyms:
                    # Mix benchmarks from the start when both are ready.
                    from itertools import zip_longest
                    apps=[j for j in jobs if j['benchmark']=='appworld']
                    jobs=[j for pair in zip_longest(apps,gyms) for j in pair if j]
                    wait([downloads[j['task']] for j in gyms]+([probe] if probe else []),timeout=2)
                record('queue',pending=len(jobs),round=jobs[0]['round'])
                active={}
                failed={}
                def quarantine(j,error):
                    failed[j['id']]=str(error)[:200]
                    record('isolated',task=j['task'],arm=j['arm'],error=failed[j['id']])
                while jobs or active:
                    if (ROOT/'HOLD').exists():
                        record('draining',active=len(active));return
                    for f in [x for x in active if x.done()]:
                        j=active.pop(f)
                        try:
                            result=f.result()
                            record('graded',task=j['task'],arm=j['arm'],score=read(result/'official.json')['score'])
                        except Exception as exc:
                            traceback.print_exc()
                            if retryable(S,j):
                                jobs.append(j)
                            else:
                                quarantine(j,exc)
                    for j in list(jobs):
                        if len(active)>=4 or (ROOT/'HOLD').exists():break
                        if j['benchmark']=='swegym':
                            ready=downloads[j['task']]
                            if not ready.done():continue
                            try:
                                ready.result()
                                if probe is None:probe=check.submit(preflight,j,None)
                                if not probe.done():continue
                                probe.result()
                            except Exception as exc:
                                traceback.print_exc()
                                jobs.remove(j);quarantine(j,exc);continue
                        jobs.remove(j)
                        retry=(S/'attempts'/j['id']).exists()
                        if retry and not retryable(S,j):
                            quarantine(j,'prior attempt requires review');continue
                        active[workers.submit(run_job,S,j['id'],launch.solve,**launch.META)]=j
                        record('fresh_retry' if retry else 'dispatch',task=j['task'],arm=j['arm'],remaining=len(jobs))
                    if active:wait(active,timeout=6,return_when=FIRST_COMPLETED)
                    elif jobs:time.sleep(6)
                if failed:
                    sp.run(['node','delta2_evo/evolution/cli.mjs','delta2_evo/datasets/pilot.json',str(S)],check=True)
                    record('review_required',failed=failed);return

if __name__=='__main__':
    try:run(*sys.argv[1:])
    except BlockingIOError:raise
    except Exception as e:
        record('hold',failure=type(e).__name__);raise
