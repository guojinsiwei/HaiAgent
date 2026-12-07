"""Run four independent paired OSWorld streams on an authorized shared ledger."""
import argparse
import concurrent.futures
import math
import os
from pathlib import Path
import sys
import time

import stream_runner
from prepare_online import ARMS, BASE, ROOT, read
from osworld_episode import task_spec


def load():
    if ROOT!=BASE/'osworld-online-100-20261106':
        raise ValueError('unexpected OSWorld experiment root')
    native=stream_runner.load_native(ROOT)
    plan=read(ROOT/'plan.json')
    manifest=read(ROOT/'manifest.json')
    if (len(manifest['tasks'])!=100 or plan['episode_workers_per_arm']!=1
        or manifest['arms']!=list(ARMS)
        or [c['after_episode'] for c in manifest['checkpoints']]!=list(range(8,100,8))
        or native.sha(manifest)!=plan['manifest_sha256']
        or native.sha(read(ROOT/'base-config.json'))!=plan['base_config_sha256']
        or str(native.RUNTIME.resolve())!=plan['runtime']
        or native.cli(plan,'lock')['sha256']!=plan['runtime_sha256']):
        raise ValueError('OSWorld experiment pin differs')
    all_tasks=manifest['tasks']+manifest['local_development_pool']+manifest['task_validation_pool']
    if len({job['id'] for job in all_tasks})!=116:
        raise ValueError('overlapping task splits')
    for job in all_tasks:
        if Path(job['task_file']).resolve().parent!=ROOT/'tasks':
            raise ValueError('pinned task escaped experiment')
        task_spec(job)
    native.check_stop(ROOT)
    return native,plan,manifest


def run(native, plan, manifest, resume):
    from python.shared_budget import SharedBudget
    auth=read(ROOT/'authorization.json')
    limit=auth.get('budget_cny')
    if (auth.get('status')!='approved' or type(limit) not in (int,float) or
        not math.isfinite(limit) or limit<=0):
        raise ValueError('explicit budget for this OSWorld experiment is required')
    if not os.environ.get(read(ROOT/'base-config.json')['api_key_env']):
        raise ValueError('start with the existing credential wrapper')
    if not resume and any((ROOT/'arms'/a/'status.json').exists() for a in ARMS):
        raise ValueError('existing experiment requires explicit resume')
    if resume and not (ROOT/'budget.sqlite').exists():
        raise ValueError('resume requires the existing ledger')
    plan['shared_budget']={'path':str(ROOT/'budget.sqlite'),'bucket':'osworld_ablation',
                           'total_limit_cny':limit,'bucket_limit_cny':limit}
    sys.path[:0]=[str(Path(plan['assets'])/'deps'),plan['osworld']]
    native.original_base_config=native.base_config

    def base_config(*args, **kwargs):
        cfg=native.original_base_config(*args, **kwargs)
        return dict(cfg,transport_recoveries=1,bounded_response_recovery=True)

    native.base_config=base_config
    lock=ROOT/'stream-runner.lock'
    with lock.open('x') as file:
        file.write(str(os.getpid()))
    try:
        budget=SharedBudget(plan['shared_budget'])
        budget.close()
        native.save(ROOT/'stream-launch.json',{'pid':os.getpid(),'runtime_sha256':plan['runtime_sha256'],
            'manifest_sha256':plan['manifest_sha256'],'workers_per_arm':1,'arms':list(ARMS),
            'shared_budget':plan['shared_budget'],'started':time.time(),'resume':resume})
        with concurrent.futures.ThreadPoolExecutor(max_workers=4) as pool:
            jobs={pool.submit(stream_runner.run_arm,native,ROOT,plan,manifest,a,resume):a for a in ARMS}
            results=[]
            for future in concurrent.futures.as_completed(jobs):
                arm=jobs[future]
                try:
                    results.append(future.result())
                except Exception as error:
                    native.save(ROOT/'arms'/arm/'stream-error.json',{'error':str(error)})
                    results.append({'arm':arm,'status':'stopped','error':str(error)})
        native.save(ROOT/'stream-completion.json',{'arms':results,'time':time.time()})
    finally:
        lock.unlink()


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    mode=parser.add_mutually_exclusive_group(required=True)
    for flag in ('--check','--start','--resume'):
        mode.add_argument(flag,action='store_true')
    args=parser.parse_args()
    native,plan,manifest=load()
    if args.check:
        configs=[native.cli(plan,'runtime-config','--registry',str(ROOT/'arms'/arm/'registry'),
            '--mode','enforce')['config'] for arm in ARMS]
        if any(config!=configs[0] for config in configs[1:]) or configs[0]['experiences']:
            raise ValueError('fresh arms need the same graph and empty experience banks')
        print('Validated 116 task hashes and four independently initialized registries. No model or GUI calls.')
    else:
        run(native,plan,manifest,args.resume)
