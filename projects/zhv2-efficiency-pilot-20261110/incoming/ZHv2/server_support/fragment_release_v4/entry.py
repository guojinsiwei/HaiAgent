"""Owned subprocesses for the two solver-seed benchmark cohorts."""
import argparse
import copy
from contextlib import nullcontext
import datetime
import fcntl
import json
import os
from pathlib import Path
import subprocess
import sys
import time


def read(p):return json.loads(p.read_text())
def write(p,value):
    p.parent.mkdir(parents=True,exist_ok=True)
    tmp=p.with_name(p.name+'.'+str(os.getpid())+'.tmp')
    tmp.write_text(json.dumps(value,indent=2));tmp.replace(p)
def now():return datetime.datetime.now(datetime.timezone.utc).isoformat()


def main(args):
    sys.path.insert(0,str(Path(__file__).resolve().parent))
    sys.path.insert(0,str(args.root.resolve()))
    import engineering_recovery
    root=args.root.resolve();settings=read(Path('/data/share/lizh639/jz-live-validation-20261104/lite-osworld-solver-glm-20261107/maintenance/zh-v3/maintenance/fragment-release-v4/settings.json'))
    shared_root=Path(settings['shared_root']).resolve()
    sys.path[:0]=settings['pythonpath']
    from additive.prepare import verify_prepared
    from additive.config import validate_config
    from additive.client import MeteredModelClient as _MeteredModelClient
    MeteredModelClient=lambda c,t,d: engineering_recovery.DeferredClient(lambda:_MeteredModelClient(c,t,d),c,d)
    from additive.experiment import _run_owned,run_training_stream,run_heldout,EpisodeEvaluator
    from additive.fragments import FragmentEvaluator as EpisodeEvaluator
    from additive.evolution import Registry
    plan=verify_prepared(Path('/data/share/lizh639/jz-live-validation-20261104/lite-osworld-solver-glm-20261107/maintenance/zh-v3/maintenance/fragment-release-v4/prepared'))
    if plan.get('design')!='solver_seed_v1':raise ValueError('solver seed cohort required')
    stop=lambda:any((r/mark).exists() for r in (root,shared_root) for mark in ('USER-STOP.json','MAINTENANCE-HOLD.json'))
    if stop():raise RuntimeError('user_stop')
    if args.mode=='episode':
        admission=shared_root/'capacity-admission.json'
        while admission.exists() and read(admission).get('paused'):
            if stop():raise RuntimeError('user_stop')
            write(args.job.parent/'admission-wait.json',dict(pid=os.getpid(),at=now(),waiting=True,
                  model_requests=0,agent_gui_actions=0,reason='environment repair admission hold'))
            time.sleep(5)
    def command(mode,extra):
        return [sys.executable,'-u',str(Path(__file__).resolve()),mode,'--root',str(root),*extra]
    if args.mode=='manager':
        suffix='' if args.manager_id=='main' else '-'+args.manager_id
        lock=(root/('manager'+suffix+'.lock')).open('a');fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        receipt=root/('launch'+suffix+'.json')
        if receipt.exists():raise RuntimeError('existing launch; no blind replay')
        workers={}
        for arm in ['full']:
            with (root/(arm+'.log')).open('x') as log:
                workers[arm]=subprocess.Popen(command('arm',['--arm',arm]),stdin=subprocess.DEVNULL,
                    stdout=log,stderr=subprocess.STDOUT,start_new_session=True)
        write(receipt,dict(pid=os.getpid(),at=now(),workers={a:p.pid for a,p in workers.items()},
              source_sha256=plan['source_sha256'],design=plan['design'],variant='ZH',settings=settings))
        exited={}
        while len(exited)<len(workers):
            for arm,p in workers.items():
                code=p.poll()
                if code is not None and arm not in exited:
                    exited[arm]=dict(code=code,at=now());write(root/('worker-exits'+suffix+'.json'),exited)
            time.sleep(2)
        return
    if args.arm != 'full':raise ValueError('ZH seventh group only executes the full arm')
    cfg=validate_config({**read(Path('/data/share/lizh639/jz-live-validation-20261104/lite-osworld-solver-glm-20261107/maintenance/zh-v3/maintenance/fragment-release-v4/prepared')/(args.arm+'.json')),'allow_live':True})
    active_client=[None]
    def clients(directory,purpose):
        directory=directory/'fragment-release-v4'
        if settings['benchmark']=='webarena_lite':
            from rpc_client import BrokerClient as _BrokerClient
            BrokerClient=lambda b,a,s: engineering_recovery.DeferredClient(lambda:_BrokerClient(b,a,s),cfg,s)
            result=BrokerClient(read(root/'broker.json'),args.arm,str(directory.resolve()))
        else:result=MeteredModelClient(cfg,read(root/'transport.json'),directory)
        active_client[0]=result
        return result
    clients.live=True
    def environments(task):
        if settings['benchmark']=='cua_lite_osworld':
            from additive.cua_lite import CUALiteEnvironment
            return CUALiteEnvironment(task,max_steps=cfg['limits']['max_steps']+1)
        from lite_worker import create_environment
        return create_environment(root,task,args.arm,client=active_client[0])
    environments.live=True
    if args.mode=='episode':
        import signal
        def cancelled(signum,frame):raise RuntimeError('ZH episode stopped by operator')
        signal.signal(signal.SIGTERM,cancelled)
        job=read(args.job);case=args.job.parent
        if job['config']!=cfg or job['source_sha256']!=plan['source_sha256']:
            raise RuntimeError('episode source/config mismatch')
        if job['task'] not in plan['tasks']:raise ValueError('task differs from frozen plan')
        if settings['benchmark']=='cua_lite_osworld':
            from admission import episode_slot
        guard=episode_slot(shared_root,case,stop) if settings['benchmark']=='cua_lite_osworld' else nullcontext()
        with guard:
            runner=_run_owned if job['purpose']=='evaluation' else lambda *a:engineering_recovery.run_owned(_run_owned,*a)
            result=runner(cfg,clients,environments,job['task'],case,job['purpose'],job['version'],stop)
        write(case/'worker-result.json',result);return
    armroot=root/'arms'/args.arm
    armroot.mkdir(parents=True,exist_ok=True)
    lock=(armroot/'coordinator.lock').open('a');fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
    write(armroot/'coordinator.json',dict(pid=os.getpid(),at=now(),source_sha256=plan['source_sha256'],variant='ZH'))
    def isolated(config,client_factory,env_factory,task,case,purpose,version,stop_requested):
        if stop_requested():raise RuntimeError('user_stop')
        case.mkdir(parents=True,exist_ok=False)
        write(case/'execution.json',dict(config=config,task=task,purpose=purpose,version=version,
                                      source_sha256=plan['source_sha256'],variant='ZH'))
        with (case/'worker.log').open('x') as log:
            p=subprocess.Popen(command('episode',['--arm',args.arm,'--job',str(case/'execution.json')]),
                 stdin=subprocess.DEVNULL,stdout=log,stderr=subprocess.STDOUT,start_new_session=True)
            write(case/'worker.json',dict(pid=p.pid,coordinator_pid=os.getpid(),at=now()))
            deadline=time.monotonic()+config['limits']['max_seconds']+settings['provision_seconds']
            while p.poll() is None:
                marker=case/'admission-wait.json'
                if marker.exists() and read(marker).get('waiting'):
                    deadline=time.monotonic()+config['limits']['max_seconds']+settings['provision_seconds']
                if stop_requested() or time.monotonic()>deadline:
                    p.terminate()
                    try:p.wait(timeout=10)
                    except subprocess.TimeoutExpired:p.kill();p.wait()
                    break
                time.sleep(.5)
        if (case/'worker-result.json').exists():return read(case/'worker-result.json')
        result=dict(task_id=task['task_id'],arm=config['arm'],split=task['split'],
                    status='paused' if stop_requested() else 'engineering_failure',official_score=None,
                    actions=None,requests=None,actual_requests=None,cost=None,version_id=version['version_id'],
                    error='episode_process_exit_'+str(p.returncode))
        write(case/'provisioning-result.json',result);return result
    sys.path.insert(0,'/data/share/lizh639/jz-live-validation-20261104/lite-osworld-solver-glm-20261107/maintenance/zh-v3/arms/full/maintenance-independent-cold-20261108')
    from independent_resume import install
    run_training_stream,run_heldout=install(root,args.arm,run_training_stream,run_heldout)
    sys.path.insert(0,'/data/share/lizh639/jz-live-validation-20261104/lite-osworld-solver-glm-20261107/maintenance/zh-v3/maintenance/fragment-release-v4')
    from fragment_resume import install
    run_training_stream,run_heldout=install(root,args.arm,run_training_stream,run_heldout)
    tasks=plan['tasks'];evaluator=None
    if cfg['features']['task_memory'] or cfg['features']['workflow_evolution']:
        evaluator=EpisodeEvaluator(cfg,[t for t in tasks if t['split'] in ('development','validation')],
            armroot/('evaluation-resume-'+str(time.time_ns()) if args.resume else 'evaluation'),
            clients,environments,stop_requested=stop,episode_runner=isolated)
    report=run_training_stream(cfg,[t for t in tasks if t['split']=='train'],armroot/'train',clients,
        environments,evaluator=evaluator,learning_every=plan['learning_every'],stop_requested=stop,
        concurrency=4,episode_runner=isolated,resume=args.resume)
    if report['status']=='completed' and not stop():
        run_heldout(cfg,[t for t in tasks if t['split']=='heldout'],armroot/'heldout',clients,environments,
            registry=Registry(armroot/'train/registry',cfg),stop_requested=stop,
            concurrency=4,episode_runner=isolated)
    write(armroot/'exit.json',dict(pid=os.getpid(),at=now(),status=report['status']))


if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('mode',choices=['manager','arm','episode'])
    p.add_argument('--root',type=Path,required=True);p.add_argument('--arm');p.add_argument('--arms',nargs='+')
    p.add_argument('--manager-id',choices=['main','cube1','cube2'],default='main')
    p.add_argument('--resume',action='store_true')
    p.add_argument('--job',type=Path);main(p.parse_args())
