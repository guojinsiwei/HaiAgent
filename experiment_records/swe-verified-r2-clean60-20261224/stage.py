"""Validate the sealed reference and stage an independent, empty run alongside it."""
from pathlib import Path
import os, sys, shutil, fcntl
from concurrent.futures import ThreadPoolExecutor
from pinned import B, OLD, ROOT, prepare, sha, read, save, require
from roll_seal import ITEMS,verified_grade
import verify15
N=ROOT/'swe-verified-r2-clean60-20261224'
PARENT='2d5271c245ab379230e483e28c6fe1746a187f5b4160164d1a88fef446b038f5'
TASKS={'pydata__xarray-4687','pydata__xarray-6599'}
def zero(pt):
    folder=OLD/'points'/pt['id']
    patch=(folder/'base.diff').read_bytes()
    require(sha(patch)==pt['patch'] and pt['origin']['score']==pt['pre_score']==0,'seed changed')
    receipt=verified_grade(ITEMS[pt['task']],patch.decode(),N/'zero'/pt['id'])
    require(receipt['score']==0 and receipt['tests']['FAIL_TO_PASS'][1]>0,'initial solution')
    save(N/'zero'/pt['id']/'verified.json',receipt)
    print('verified zero',pt['task'],receipt['tests'],flush=True)
def stage():
    p,mem=prepare()
    require(p['id']==PARENT and len(p['jobs'])==150 and verify15.verify(p)['calls']==15,'parent mismatch')
    require(B==Path.cwd() and not N.exists() and N.resolve()==N,'new directory required')
    N.mkdir(mode=0o700)
    (N/'maintenance').mkdir(mode=0o700)
    for name in ('host.py','official_route.py','official_client.py','sse_merge.py','preflight.py','settings200.py',
                 'limit200.py','fork_gate.py','dispatch.py','pinned.py','verify15.py','worker.mjs','conditions.mjs','route.yml',
                 'test_limit200.py','test_recovery.py','test_official_client.py','test_sse_merge.py'):
        require(sha((B/name).read_bytes())==p['sources'][B.name+'/'+name],'source change')
        shutil.copyfile(B/name,N/name)
    for name in ('decision_feedback.py','managed.py','test_feedback.py'):
        source=B/'maintenance'/name
        require(sha(source.read_bytes())==read(B/'maintenance'/'manifest.json')[name],'feedback drift')
        shutil.copyfile(source,N/'maintenance'/name)
    save(N/'parent.json',dict(id=p['id'],observations=read(B/'offline-check.json')['checks'],version=read(B/'validation.json')['plan']))
    with (N/'zero.lock').open('x') as z:
        fcntl.flock(z,fcntl.LOCK_EX|fcntl.LOCK_NB)
        with ThreadPoolExecutor(2) as pool:
            list(pool.map(zero,[x for x in p['points'] if x['task'] in TASKS]))
if __name__=='__main__':
    os.umask(0o077)
    stage()
