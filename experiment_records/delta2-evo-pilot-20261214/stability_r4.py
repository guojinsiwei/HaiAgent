"""One bounded four-task R4 stability check. No promotion or retries."""
from concurrent.futures import ThreadPoolExecutor, wait, FIRST_COMPLETED
from pathlib import Path
import os, importlib, json, fcntl, traceback, time
from delta2_evo.deployment import launch,gate
from delta2_evo.run_job import run_job
c=importlib.import_module('delta2_evo.deployment.continue')
s=launch.STUDY
prev=Path('/mnt/data3/surf3/delta2-evo-pilot-20261214-r3')
names=['swegym:pandas-dev__pandas-55370','appworld:b0a8eae_3','swegym:dask__dask-10750','appworld:287e338_1']
def main():
    os.umask(0o077)
    os.environ['PATH']=str(Path.cwd())+':'+os.environ['PATH']
    if not (prev/'HOLD').exists() or not (s/'FIRST_ROUND_ONLY').exists():raise RuntimeError('hold marker missing')
    if 'PREFLIGHT_OK 3' not in Path('preflight.log').read_text() or 'CRITIC_FEEDBACK_OK' not in Path('smoke-fixture.log').read_text():
        raise RuntimeError('preflight incomplete')
    jobs=c.read(s/'pending.json')
    ref=c.read(s/'pilot-reference.json')
    if [j['task'] for j in jobs]!=names or not all(j in ref and j['round']==0 and j['arm']=='parent' and j['source']=='92460d020ce5037bc0733ca3927f94115bed98a87b02bfafb83c4c1a95973759' for j in jobs):
        raise RuntimeError('trial selection changed')
    if any((s/'attempts').glob('*')) or any((s/'results').glob('*')):raise RuntimeError('trial already attempted')
    launch.install_prebuilt()
    c.install_prep()
    print(gate.verify(),flush=True)
    active,passed,failed={},{},[]
    with ThreadPoolExecutor(4) as pool:
        while jobs or active:
            for f in list(active):
                if f.done():
                    task=active.pop(f)
                    try:
                        passed[task]=c.read(f.result()/'official.json')['score']
                    except Exception:
                        traceback.print_exc()
                        failed.append(task)
            count=len(list((prev/'study/attempts').glob('*/in-flight')))
            if (Path('HOLD').exists() or not (prev/'HOLD').exists() or failed):
                if not active:break
            else:
                for j in list(jobs):
                    if len(active)+count>=4 or Path('HOLD').exists():break
                    if j['task']==names[-1] and count:continue
                    jobs.remove(j)
                    active[pool.submit(run_job,s,j['id'],launch.solve,**launch.META)]=j['task']
            c.record('running',live=list(active.values()),old_active=count,waiting=[j['task'] for j in jobs],graded=passed,failed=failed)
            if active:wait(active,timeout=12,return_when=FIRST_COMPLETED)
            elif jobs:time.sleep(10)
    c.record('review_required' if failed or jobs else 'finished',graded=passed,failed=failed,waiting=[j['task'] for j in jobs])
if __name__=='__main__':
    with open('live.lock','a') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        try:main()
        except Exception as e:
            c.record('hold',failure=type(e).__name__)
            raise
