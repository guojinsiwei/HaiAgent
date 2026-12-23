"""R4.3 fresh paired SWE-Gym repair checks only. Keep old scores and all attempts."""
from concurrent.futures import ThreadPoolExecutor, as_completed
import fcntl,importlib,json,os,traceback
from pathlib import Path
from delta2_evo.deployment import launch,gate
from delta2_evo.run_job import run_job
from delta2_evo.datasets.build import digest
c=importlib.import_module('delta2_evo.deployment.continue')
root=Path.cwd()
s=root/'study'
old=root.parent/'delta2-evo-pilot-20261214-r42-repair4'/'study'
names=['swegym:conan-io__conan-15185','swegym:dask__dask-10556']
experiment='12e60401e5618501e25845751c34f68d287609097eaf9462d0b8675364f1c161'
def lines(path):
    return [json.loads(x) for x in path.read_bytes().splitlines()]
def verify_previous(j):
    prev,=[p for p in c.read(old/'pending.json') if p['task']==j['task']]
    assert prev['experiment']=='ca88357bd2f78b3170cd58e6350a853d2dcb819d59db76c819293865f9cd6ece'
    assert prev['policy']==j['policy'] and prev['source']!=j['source'] and prev['id']!=j['id']
    assert prev['workerId']==j['workerId'] and prev['arm']==j['arm']
    assert not (old/'attempts'/prev['id']/'in-flight').exists()
    a=old/'results'/prev['id']
    assert c.read(a/'official.json')==dict(id=j['task'],score=0)
    assert c.read(a/'run.json')['engineeringClean'] is True and not (a/'provider-stop.json').exists()
    e=lines(a/'provider-events.jsonl')
    l=lines(a/'host-ledger.jsonl')
    req=[x['lease'] for x in e if x['event']=='request']
    assert len(req)==len(set(req))>0
    assert not any(x['event']=='reconciliation_required' for x in e)
    for lease in req:
        assert [x['event'] for x in e if x.get('lease')==lease and
                x['event'] in ('request','settlement_accepted','release')]==['request','settlement_accepted','release']
    paid=[(x['lease'],x['usage']) for x in e if x['event']=='settlement_accepted']
    assert [k for k,u in paid]==req and paid==[(x['lease'],x['usage']) for x in l if x['event']=='settled']
def main():
    jobs=c.read(s/'pending.json')
    plan=c.read(s/'plan.json')
    assert not any((s/'attempts').glob('*')) and not any((s/'results').iterdir())
    assert [j['task'] for j in jobs]==names
    assert digest([plan['manifestId'],plan['source'],plan['protocol'],0,names,jobs[0]['policy']])==experiment
    for j in jobs:
        assert j['experiment']==experiment and j['arm']=='parent' and j['round']==0 and j['split']=='train'
        assert j['policyId']=='599604859c1002a82e435855971b2f4f3c5aafd7e3c27f298fa59ab2b24cd12f'
        assert (root/'checks'/(j['id']+'.pass')).read_text()==j['task']
        verify_previous(j)
    for other in root.parent.glob('delta2-evo-*/study/attempts/*/in-flight'):
        for p in other.parent.glob('*/job.json'):
            if c.read(p)['task'] in names:raise RuntimeError('overlap')
    assert not (root/'HOLD').exists()
    launch.install_prebuilt()
    c.install_prep()
    import time
    from urllib.error import URLError
    for n in range(4):
        try:
            proof=gate.verify()
            break
        except (URLError, OSError):
            if n==3:raise
            time.sleep(2**n)
    (root/'route-start.json').write_text(json.dumps(proof))
    print('verified',proof,flush=True)
    active,graded,failed={},{},{}
    def record():
        c.record('running' if active else ('review_required' if failed else 'finished'),
                 live=list(active.values()),graded=graded,failed=failed,waiting=[])
    with ThreadPoolExecutor(2) as pool:
        for j in jobs:
            if (root/'HOLD').exists(): raise RuntimeError('hold')
            active[pool.submit(run_job,s,j['id'],launch.solve,**launch.META)]=j['task']
        record()
        for f in as_completed(active):
            name=active.pop(f)
            try:graded[name]=c.read(f.result()/'official.json')['score']
            except Exception as exc:
                traceback.print_exc()
                failed[name]=type(exc).__name__
            record()
if __name__=='__main__':
    os.umask(0o077)
    os.environ['PATH']=str(root)+':'+os.environ['PATH']
    if not __debug__: raise RuntimeError('validation required')
    with open('live.lock','a') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        try:main()
        except Exception as exc:
            c.record('hold',failure=type(exc).__name__)
            raise
