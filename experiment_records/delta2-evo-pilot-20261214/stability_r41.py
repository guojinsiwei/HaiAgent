"""Independent stability cohort, four slots, one fresh attempt per task."""
import os,time,json,fcntl,importlib,traceback
from concurrent.futures import ThreadPoolExecutor,wait,FIRST_COMPLETED
from pathlib import Path
from delta2_evo.deployment import launch,gate
from delta2_evo.run_job import run_job
from delta2_evo.datasets.build import digest

c=importlib.import_module('delta2_evo.deployment.continue')
s=launch.STUDY
root=s.parent
experiment='05be17ce72979afff21fd8597a49a7db71b7fffa2e35afb7b2a8c4631bb79f22'
policy='599604859c1002a82e435855971b2f4f3c5aafd7e3c27f298fa59ab2b24cd12f'
resume='appworld:b0a8eae_3'

def validate():
    jobs=c.read(s/'pending.json')
    manifest=c.read(s/'expansion.json')
    plan=c.read(s/'plan.json')
    allowed={t['id'] for batch in plan['batches'] for t in batch if t['sourceSplit']==t['split']=='train'}
    names=[j['task'] for j in jobs]
    if (len(jobs)!=13 or len(set(names))!=13 or names!=manifest['tasks'] or not set(names)<=allowed
        or names[0]!=resume or digest([plan['manifestId'],plan['source'],plan['protocol'],0,names,jobs[0]['policy']])!=experiment
        or any(j['arm']!='parent' or j['round']!=0 or j['experiment']!=experiment or j['policyId']!=policy
               or j['split']!='train' or j['protocol']!=plan['protocol'] or j['workerId']!=plan['workerId'] for j in jobs)):
        raise RuntimeError('stability cohort changed')
    if any((s/'attempts').glob('*')) or any((s/'results').glob('*')):raise RuntimeError('already attempted')
    for prev in root.parent.glob('delta2-evo-pilot-20261214*'):
        if prev==root:continue
        for f in prev.glob('study/attempts/*/*/job.json'):
            x=c.read(f)
            if x['task'] not in names:continue
            if (f.parent.parent/'in-flight').exists() or x['task']!=resume:raise RuntimeError('overlapping attempt')
            if prev.name.endswith('-r4'):
                a=f.parent/'audit'
                stream=[json.loads(z) for z in (a/'provider-events.jsonl').read_text().splitlines()]
                if ((a/'official.json').exists() or c.read(a/'provider-stop.json')['reason']!='gpt_caller_cancelled'
                    or {i['lease'] for i in stream if i['event']=='request'}!={i['lease'] for i in stream if i['event']=='settlement_accepted'}):
                    raise RuntimeError('check previous interrupted run')
    return jobs

def main():
    jobs=validate()
    launch.install_prebuilt()
    c.install_prep()
    route=gate.verify()
    (root/'route-start.json').write_text(json.dumps(route))
    print('route',route,flush=True)
    active,graded,failed={},{},{}
    started=time.monotonic()
    with ThreadPoolExecutor(4) as pool:
        while jobs or active:
            for f in list(active):
                if not f.done():continue
                j=active.pop(f)
                try:
                    graded[j['task']]=c.read(f.result()/'official.json')['score']
                    print('graded',j['task'],graded[j['task']],flush=True)
                except Exception as exc:
                    traceback.print_exc()
                    failed[j['task']]=type(exc).__name__
                    print('quarantine',j['task'],failed[j['task']],flush=True)
            for j in list(jobs):
                if len(active)>=4 or (root/'HOLD').exists():break
                mark=root/'checks'/j['id']
                if not mark.with_suffix('.pass').exists():
                    if mark.with_suffix('.error').exists() or time.monotonic()-started>3000:
                        failed[j['task']]='preflight'
                        jobs.remove(j)
                    continue
                if mark.with_suffix('.pass').read_text()!=j['task']:raise RuntimeError('wrong precheck')
                gate.verify()
                if (root/'HOLD').exists():break
                jobs.remove(j)
                active[pool.submit(run_job,s,j['id'],launch.solve,**launch.META)]=j
                print('started',j['task'],flush=True)
            held=(root/'HOLD').exists()
            phase=('draining' if active else 'manual_hold') if held else ('running' if active or jobs else 'review_required' if failed else 'finished')
            c.record(phase,live=[j['task'] for j in active.values()],waiting=[j['task'] for j in jobs],graded=graded,failed=failed)
            if active:wait(active,timeout=10,return_when=FIRST_COMPLETED)
            elif held:break
            elif jobs:time.sleep(5)
if __name__=='__main__':
    os.umask(0o077)
    os.environ['PATH']=str(root)+':'+os.environ['PATH']
    with open('live.lock','a') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        try:main()
        except Exception as exc:
            c.record('hold',failure=type(exc).__name__)
            raise
