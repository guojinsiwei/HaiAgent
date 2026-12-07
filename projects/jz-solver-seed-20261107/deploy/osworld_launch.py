"""Six independent coordinators, two isolated episode processes per arm."""
import argparse
import datetime
import fcntl
import json
import os
from pathlib import Path
import signal
import sqlite3
import subprocess
import sys
import time


def read(p):return json.loads(p.read_text())
def write(p,v):
    tmp=p.with_suffix(p.suffix+'.tmp');tmp.write_text(json.dumps(v,indent=2));tmp.replace(p)
def now():return datetime.datetime.now(datetime.timezone.utc).isoformat()


def main(args):
    root,stage=args.root.resolve(),args.stage.resolve()
    sys.path[:0]=[str(stage/'runtime'),str(stage/'runtime/yz_source'),str(stage/'OSWorld-official')]
    from additive.launch import transport,cpu_factory
    from additive.client import MeteredModelClient
    from additive.config import ARMS,validate_config
    from additive.prepare import verify_prepared
    from additive.experiment import _run_owned,run_training_stream,run_heldout,EpisodeEvaluator
    from additive.evolution import Registry
    plan=verify_prepared(root/'prepared')
    if plan['source_sha256']!=read(stage/'prepared/plan.json')['source_sha256']:
        raise RuntimeError('root and staged source differ')
    stop=lambda:(root/'USER-STOP.json').exists() or (root/'MAINTENANCE-HOLD.json').exists()
    if stop():raise RuntimeError('explicit user stop or deployment hold')
    key=Path('/data/share/lizh639/.runtime-secrets/taotoken-backup-20261028.key')
    pin=read(stage/'official-pin.json')
    def current_transport():
        with sqlite3.connect('file:'+str(root/'budget.sqlite')+'?mode=ro',uri=True) as db:
            limits=dict(db.execute('select name,amount from limits'))
        budget=limits['total']
        if budget!=limits['bucket:six-glm'] or not 0<budget<=1000:
            raise RuntimeError('shared ledger limits disagree')
        result=read(stage/'glm-transport.json')
        result.update(api_key_env='SUZ_API_KEY',budget_cny=budget,shared_budget={'path':str(root/'budget.sqlite'),'bucket':'six-glm','total_limit_cny':budget,'bucket_limit_cny':budget},transport_gate_directory=str(root/'transport-gate'))
        result['transport_start_interval']=10.0
        result['rate_limit_recoveries']=2
        return result
    env=dict(os.environ,PYTHONPATH=':'.join([str(stage/'runtime'),str(stage/'runtime/yz_source'),str(stage/'OSWorld-official')]),
             PATH=str(Path(sys.executable).parent)+':'+os.environ['PATH'],
             NVIDIA_VISIBLE_DEVICES='void',CUDA_VISIBLE_DEVICES='')
    def command(mode,extra):
        return [sys.executable,'-u',str(Path(__file__).resolve()),mode,'--root',str(root),'--stage',str(stage),*extra]
    if args.mode=='manager':
        lock=(root/'official-twelve.lock').open('a');fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        if (root/'launch.json').exists():raise RuntimeError('existing launch; inspect instead of replay')
        current_transport()
        workers={}
        for arm in ARMS:
            if stop():raise RuntimeError('user_stop')
            with (root/(arm+'.log')).open('x') as log:
                workers[arm]=subprocess.Popen(command('arm',['--arm',arm]),cwd=stage/'OSWorld-official',env=env,
                    stdin=subprocess.DEVNULL,stdout=log,stderr=subprocess.STDOUT,start_new_session=True)
        receipt={'pid':os.getpid(),'at':now(),'model':plan['model'],'source_sha256':plan['source_sha256'],
          'workers':{a:p.pid for a,p in workers.items()},'worker_sources':{a:plan['source_sha256'] for a in ARMS},
          'worker_runtime':{a:str(stage/'runtime') for a in ARMS},'worker_environment':{a:str(stage/'OSWorld-official') for a in ARMS},
          'episode_concurrency':32,'per_arm_concurrency':6,'model_request_slots':32,'request_start_interval_seconds':10,
          'vm_boot_slots':4,'cpu_only':True,'upstream_commit':pin['upstream_commit'],
          'restart_from_empty_registry':True,'invalidated_archive':str(root/'protocol-v2-invalidated')}
        write(root/'launch.json',receipt)
        write(root/'maintenance/protocol-migration.json',dict(receipt,status='completed',phase='official_clean_restart_12'))
        # Each group failure is recorded separately; it never terminates peers.
        exited={}
        while len(exited)<len(workers):
            for arm,p in workers.items():
                code=p.poll()
                if code is not None and arm not in exited:
                    exited[arm]={'code':code,'at':now()};write(root/'worker-exits.json',exited)
            time.sleep(2)
        return
    cfg=validate_config({**read(root/'prepared'/(args.arm+'.json')),'allow_live':True})
    def clients(directory,purpose):return MeteredModelClient(cfg,current_transport(),directory)
    clients.live=True
    environments=cpu_factory(stage/'OSWorld-official',root,provider_sha256=pin['provider_sha256'])
    if args.mode=='episode':
        job=read(args.job);case=args.job.parent
        if job['config']!=cfg or job['source_sha256']!=plan['source_sha256']:
            raise RuntimeError('episode configuration/source mismatch')
        expected_task=next(t for t in plan['tasks'] if t['task_id']==job['task']['task_id'])
        if expected_task!=job['task']:raise RuntimeError('task differs from frozen plan')
        result=_run_owned(cfg,clients,environments,job['task'],case,job['purpose'],job['version'],stop)
        write(case/'worker-result.json',result)
        return
    armroot=root/'arms'/args.arm
    armroot.mkdir(parents=True,exist_ok=False)
    lock=(armroot/'coordinator.lock').open('a');fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
    write(armroot/'official-runtime.json',{'pid':os.getpid(),'source_sha256':plan['source_sha256'],
          'upstream_commit':pin['upstream_commit'],'environment':str(stage/'OSWorld-official'),
          'phase':'starting','prior_results':0,'per_arm_concurrency':6})
    def run_isolated(config,client_factory,env_factory,task,case,purpose,version,stop_requested):
        if stop_requested():raise RuntimeError('user_stop')
        case.mkdir(parents=True,exist_ok=False)
        job={'config':config,'task':task,'purpose':purpose,'version':version,'source_sha256':plan['source_sha256']}
        write(case/'execution.json',job)
        with (case/'worker.log').open('x') as log:
            process=subprocess.Popen(command('episode',['--arm',args.arm,'--job',str(case/'execution.json')]),
                cwd=stage/'OSWorld-official',env=env,stdin=subprocess.DEVNULL,stdout=log,
                stderr=subprocess.STDOUT,start_new_session=True)
            write(case/'worker.json',{'pid':process.pid,'coordinator_pid':os.getpid(),'at':now(),'source_sha256':plan['source_sha256']})
            deadline=time.monotonic()+config['limits']['max_seconds']+2520
            interrupted=False
            while process.poll() is None:
                if stop_requested() or time.monotonic()>deadline:
                    interrupted=True;process.terminate()
                    try:process.wait(timeout=10)
                    except subprocess.TimeoutExpired:process.kill();process.wait()
                    break
                time.sleep(.5)
        resultfile=case/'worker-result.json'
        if resultfile.exists():return read(resultfile)
        # No retry: preserve calls and GUI traces; unknown costs remain reserved.
        result={'task_id':task['task_id'],'arm':config['arm'],'split':task['split'],
                'status':'paused' if stop_requested() else 'engineering_failure','official_score':None,
                'actions':None,'requests':None,'actual_requests':None,'cost':None,
                'version_id':version['version_id'],'error':'episode_worker_timeout' if interrupted else
                'episode_worker_exit_'+str(process.returncode)}
        write(case/'provisioning-result.json',result)
        return result
    tasks=plan['tasks'];evaluator=None
    if cfg['features']['task_memory']:
        evaluator=EpisodeEvaluator(cfg,[t for t in tasks if t['split'] in ('development','validation')],
                 armroot/'evaluation',clients,environments,stop_requested=stop)
    report=run_training_stream(cfg,[t for t in tasks if t['split']=='train'],armroot/'train',clients,environments,
                 evaluator=evaluator,stop_requested=stop,concurrency=6,episode_runner=run_isolated)
    if report['status']=='completed' and not stop():
        run_heldout(cfg,[t for t in tasks if t['split']=='heldout'],armroot/'heldout',clients,environments,
              registry=Registry(armroot/'train/registry',cfg),stop_requested=stop,concurrency=6,episode_runner=run_isolated)
    write(armroot/'official-worker-exit.json',{'pid':os.getpid(),'at':now(),'status':report['status']})


if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('mode',choices=['manager','arm','episode'])
    parser.add_argument('--root',type=Path,required=True);parser.add_argument('--stage',type=Path,required=True)
    parser.add_argument('--arm');parser.add_argument('--job',type=Path)
    main(parser.parse_args())
