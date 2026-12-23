"""Run only registered Delta2-Evo jobs from the pinned study on surf3."""
import os, subprocess as sp, json, sys, tempfile, uuid, time, shutil, fcntl
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor, as_completed
from delta2_evo.run_job import run_job,run_study
from delta2_evo.datasets.host import evaluate,bind
from .gate import gate
from .reviewer import reviewer

ROOT=Path.cwd()
STUDY=ROOT/'study'
ASSETS=ROOT/'assets'
META=dict(app_data=ASSETS/'assets/data',app_image='delta2-evo-appworld:20261214',gym_parquet=ASSETS/'swegym.parquet')

def excluded(directory):
    from .gate import SLOTS
    return SLOTS.excluded(directory) if hasattr(SLOTS,"excluded") else 0

def solve(*,job,spec,directory,evo_policy,offline=False):
    name='evo-'+uuid.uuid4().hex[:16]
    args=['docker','run','--init','--rm','-i','--name',name,*spec['dockerArgs']]
    env={**spec['environment'],'EVO_DOMAIN':job['benchmark'],'DSH_HOME':'/audit/home','DSH_TELEMETRY_DISABLED':'1','DELTA2_REVIEW':'isolated',
         'PATH':'/opt/node/bin:/opt/miniconda3/envs/testbed/bin:/opt/miniconda3/bin:/usr/local/bin:/usr/bin:/bin',
         'DSH_PERMISSION_MODE':'danger-full-access','DSH_APPROVAL_POLICY':'never','PYTHONDONTWRITEBYTECODE':'1'}
    # Same non-root Docker task boundary as the environment preflight. No Docker
    # socket, raw credentials, host data, evaluator, or outbound Internet.
    for k,v in env.items():args+=['-e',k+'='+v]
    for src,target in [(ASSETS/'node','/opt/node'),(ASSETS/'kz/node_modules','/opt/node_modules'),
                       (ASSETS/'kz/config/common.patch.yml','/opt/common.yml')]:
        args+=bind(src,target)
    for item in ['host','evolution','infra','profiles','src','package.json','deployment/worker.mjs','deployment/route.yml']:
        args+=bind(ROOT/'delta2_evo'/item,'/opt/delta2_evo/'+item)
    args+=bind(directory,'/audit',False)
    with gate(job,evo_policy,directory,offline) as d, reviewer(spec,d,directory):
        args+=bind(d,'/run/evo')
        cmd=['/opt/node/bin/node','/opt/node_modules/@deepseek-ai/dsh/lib/bin.js','--profile','headless',
             '--patch','/opt/common.yml','--patch','/opt/delta2_evo/deployment/route.yml','--json','-']
        args += [spec['image'],'bash','-ec','exec "$@" < EVO_TASK.md','evo',*cmd]
        with (directory/'dsh.jsonl').open('xb') as out,(directory/'dsh.stderr').open('xb') as err:
            p=sp.Popen(args,stdin=sp.DEVNULL,stdout=out,stderr=err)
            begin=time.monotonic()
            while p.poll() is None:
                if (directory/'provider-stop.json').exists() or time.monotonic()-begin>(50 if offline else (3000 if job["benchmark"]=="swepro" else 7200)-job["prefix_seconds"]+excluded(directory)):
                    sp.run(['docker','stop','-t','5',name],timeout=30)
                    p.wait(timeout=15)
                    if not offline and job["benchmark"]=="swepro" and not (directory/'provider-stop.json').exists():
                        (directory/'sandbox-timeout').write_text('3000')
                        break
                    if not offline:raise RuntimeError('provider or time limit stop')
                    break
                time.sleep(0.5)
        if offline:
            assert (directory/'host-ledger.jsonl').is_file(), 'DSH did not reach local preflight gate'
            return True
        if (p.returncode and not (job['benchmark']=='swepro' and (directory/'sandbox-timeout').is_file())) or (directory/'provider-stop.json').exists():
            raise RuntimeError('solver stopped '+str(p.returncode))
    return True

def install_prebuilt():
    # The upstream build helper expects intermediate build images even with an
    # official prebuilt instance. Resolve ONLY the exact prebuilt instance here.
    # run_instance, its test patch, test command, and scoring remain unmodified.
    from swebench.harness import docker_build
    def prebuilt(spec,client,logger,nocache):
        ref='xingyaoww/sweb.eval.x86_64.'+spec.instance_id.lower().replace('__','_s_')+':latest'
        canonical=client.images.get(ref)
        if nocache or not canonical.attrs.get('RepoDigests') or canonical.id!=client.images.get(spec.instance_image_key).id:
            raise RuntimeError('Missing matching prebuilt SWE-Gym image')
        logger.info('Verified prebuilt %s %s',ref,canonical.id)
    docker_build.build_instance_image=prebuilt

def main(mode):
    os.umask(0o077)
    install_prebuilt()
    jobs=json.loads((STUDY/'pending.json').read_bytes())
    if mode.startswith('check-'):
        job=next(j for j in jobs if j['benchmark']==mode[6:])
        p=Path(tempfile.mkdtemp(dir=ROOT,prefix='offline-'+mode+'-'))
        print(p,flush=True)
        def dry(spec):
            return solve(job=job,spec=spec,directory=p,evo_policy=STUDY/'policies'/(job['policyId']+'.json'),offline=True)
        print(evaluate(job,p,p/'env',dry,**META))
        print((p/'official.json').read_text())
        return
    with open('live.lock','a') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        if mode=='study':
            run_study(STUDY,solve,workers=4,**META)
        elif mode in ['first','rest-app','first-gym']:
            domain='swegym' if mode=='first-gym' else 'appworld'
            batch=[j for j in jobs if j['benchmark']==domain and not (STUDY/'results'/j['id']).exists()]
            assert all(j['round']==0 and j['arm']=='parent' for j in batch)
            if mode.startswith('first'):batch=batch[:1]
            with ThreadPoolExecutor(4) as pool:
                futures={pool.submit(run_job,STUDY,j['id'],solve,**META):j['task'] for j in batch}
                for f in as_completed(futures):
                    print(futures[f],f.result(),flush=True)
        else:raise ValueError(mode)
if __name__=='__main__':main(sys.argv[1])
