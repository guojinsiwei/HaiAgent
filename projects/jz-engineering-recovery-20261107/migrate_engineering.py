"""Per-arm, scored-evidence-preserving engineering replay. No global restart."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import signal
import subprocess
import sys
import time

def read(p):return json.loads(Path(p).read_text())
def write(p,v):
    p=Path(p);p.parent.mkdir(parents=True,exist_ok=True)
    q=p.with_name(p.name+'.tmp');q.write_text(json.dumps(v,indent=2));q.replace(p)
def process(pid):
    try:
        s=Path('/proc/%s/stat'%pid).read_text().split(') ',1)[1].split()
        return s[0],s[19],Path('/proc/%s/cmdline'%pid).read_bytes().replace(b'\0',b' ').decode(errors='replace')
    except FileNotFoundError:return None
def alive(pid):
    p=process(pid);return p is not None and p[0] not in ('Z','X')
def workers(directory,coordinator):
    found=[]
    markers=[*(directory/'train').glob('task-*/worker.json'),
             *(directory/'heldout').glob('task-*/worker.json')]
    for evaluation in directory.glob('evaluation*'):
        if evaluation.is_dir():markers.extend(evaluation.glob('case-*/worker.json'))
    for p in markers:
        w=read(p);pid=w['pid']
        if w.get('coordinator_pid')!=coordinator:continue
        proc=process(pid)
        if not proc or proc[0] in ('Z','X') or not proc[2]:continue
        if str(p.parent/'execution.json') not in proc[2]:continue
        guard=p.parent/'engineering-zero-start.json'
        zero=(guard.exists() and read(guard).get('pid')==pid
              and not (p.parent/'model').exists() and not (p.parent/'episode').exists())
        found.append({'pid':pid,'start':proc[1],'case':p.parent,'zero':zero})
    return found

def reconcile(root,arm,stage):
    directory=root/'arms'/arm;archive=stage/'invalidated'/arm
    archive.mkdir(parents=True,exist_ok=False)
    manifest={'schema_version':1,'authorized_scope':'completed engineering failures, fresh isolated episodes',
              'engineering_rerun':[],'derived_version':[],'unknown_receipts':[]}
    for split in ('train','heldout'):
        reuse={'schema_version':1,'root':str(root),'archive':str(archive/split),'retained':{}}
        for case in sorted((directory/split).glob('task-*')):
            job=read(case/'execution.json');tid=job['task']['task_id']
            result_file=next((n for n in ('episode/result.json','provisioning-result.json') if (case/n).exists()),None)
            if result_file is None:
                zero=case/'engineering-zero-start.json'
                if zero.exists() and not (case/'model').exists() and not (case/'episode').exists():
                    dest=archive/'zero-start'/split/case.name
                    dest.parent.mkdir(parents=True,exist_ok=True);case.rename(dest);continue
                # An exited old episode may have unresolved billing; keep all
                # evidence/reservations. Explicit user authorization covers a
                # NEW episode, never resubmission of its old model request.
                write(case/'provisioning-result.json',dict(task_id=tid,arm=arm,split=split,
                    status='engineering_failure',official_score=None,actions=None,actual_requests=None,
                    version_id=job['version']['version_id'],error='exited attempt lacks final receipt; fresh episode authorized'))
                result_file='provisioning-result.json';manifest['unknown_receipts'].append(tid)
            result=read(case/result_file)
            if result['status']=='paused':raise RuntimeError('user-paused attempt requires explicit reconciliation')
            if result['status']=='engineering_failure' and 'budget' not in str(result.get('error','')).lower():
                dest=archive/'engineering-failure'/split/case.name
                dest.parent.mkdir(parents=True,exist_ok=True)
                assert case.resolve().is_relative_to(root) and dest.resolve().is_relative_to(root)
                case.rename(dest);manifest['engineering_rerun'].append({'task_id':tid,'split':split,'archive':str(dest),'old_requests':result.get('actual_requests')})
                continue
            names=['execution.json',result_file]
            if (case/'episode/trajectory.json').exists():names.append('episode/trajectory.json')
            reuse['retained'][tid]={'case':str(case.resolve()),'result_file':result_file,
                                  'sha256':{n:hashlib.sha256((case/n).read_bytes()).hexdigest() for n in names}}
        manifest[split]=reuse
        for name in ('status.json','results.json','config.json','tasks.json'):
            p=directory/split/name
            if p.exists():shutil.copy2(p,archive/(split+'-'+name))
    for p in [directory/'train/registry',*(directory/'train').glob('update-*'),*directory.glob('evaluation*')]:
        if p.exists():
            dest=archive/'derived-state'/p.relative_to(directory)
            dest.parent.mkdir(parents=True,exist_ok=True);p.rename(dest)
    write(directory/'engineering-reconciliation.json',manifest)
    return manifest

def prepare(root,arms,stage,launch_path):
    launch=read(launch_path)
    entries=set(launch.get('worker_entry',{}).get(a,launch.get('active_entry','')) for a in arms)
    if entries=={''}:entries={str(root/'launch-protocol-v3.py')}
    assert len(entries)==1, 'mixed entry versions require separate migration'
    old=Path(next(iter(entries)));source=old.read_text()
    if (stage/'old-entry-before-guard.py').exists():source=(stage/'old-entry-before-guard.py').read_text()
    else:(stage/'old-entry-before-guard.py').write_text(source)
    new=source.replace('protocol-v3-reconciliation.json','engineering-reconciliation.json')
    new=new.replace("directory/'protocol-v3'","directory/'engineering-v1'").replace("directory/'zh-r2'","directory/'engineering-v1-zh'")
    if 'engineering-reconciliation.json' not in new:
        needle='episode_runner=isolated,resume=args.resume)';assert new.count(needle)==1
        new=new.replace(needle,"episode_runner=isolated,resume=args.resume, replay_manifest=read(armroot/'engineering-reconciliation.json')['train'])")
        needle='concurrency=settings[\'per_arm_concurrency\'],episode_runner=isolated)';assert new.count(needle)==1
        new=new.replace(needle,"concurrency=settings['per_arm_concurrency'],episode_runner=isolated, replay_manifest=read(armroot/'engineering-reconciliation.json')['heldout'])")
    needle='def main(args):\n';assert new.count(needle)==1
    prefix="    sys.path.insert(0,"+repr(str(stage))+')\n    import engineering_recovery\n'
    new=new.replace(needle,needle+prefix)
    needle='    from additive.evolution import Registry\n';assert needle in new
    new=new.replace(needle,needle+'    import additive.experiment as _experiment\n    _experiment.reusable_result=engineering_recovery.reusable_result\n')
    needle="result=_run_owned(cfg,clients,environments,job['task'],case,job['purpose'],job['version'],stop)"
    assert new.count(needle)==1
    new=new.replace(needle,"result=engineering_recovery.run_owned(_run_owned,cfg,clients,environments,job['task'],case,job['purpose'],job['version'],stop)")
    from engineering_recovery import deferred_entry
    new=deferred_entry(new)
    compile(new,'engineering-launch.py','exec')
    target=stage/'engineering-launch.py'
    if target.exists():assert target.read_text()==new,'engineering entry drift'
    else:target.write_text(new)
    guard='''    if args.mode=='episode':
        _hold=Path(STAGE)/'holds'/(args.arm+'.json')
        while _hold.exists():
            if (args.root/'USER-STOP.json').exists():raise RuntimeError('user_stop')
            _v=dict(pid=os.getpid(),waiting=True,model_requests=0,agent_gui_actions=0,reason='engineering replay safe boundary')
            write(args.job.parent/'engineering-zero-start.json',_v)
            write(args.job.parent/'admission-wait.json',_v)
            time.sleep(2)
'''.replace('STAGE',repr(str(stage)))
    guarded=source.replace('def main(args):\n','def main(args):\n'+guard)
    compile(guarded,str(old),'exec')
    if old.read_text()!=guarded:
        temp=old.with_name(old.name+'.engineering-'+str(os.getpid())+'.tmp')
        temp.write_text(guarded);temp.replace(old)
    return stage/'engineering-launch.py'

def main(args):
    root=args.root.resolve();assert not (root/'USER-STOP.json').exists()
    stage=root/'maintenance/engineering-replay-v1';stage.mkdir(parents=True,exist_ok=True)
    state_path=stage/('migration-'+args.name+'.json')
    if state_path.exists():
        assert args.resume_waiting,'inspect prior migration instead of duplicating it'
        prior=read(state_path)
        assert not alive(prior['pid']),'previous migration still alive'
        assert all(v['phase']=='waiting_safe_boundary' for v in prior['arms'].values()),'mutation already started; manual reconciliation required'
        assert not (stage/'invalidated').exists(),'prior reconciliation already wrote evidence'
        state_path.rename(state_path.with_name(state_path.stem+'-before-io-fix-'+str(time.time_ns())+'.json'))
    shutil.copy2(Path(__file__).with_name('engineering_recovery.py'),stage/'engineering_recovery.py')
    launch_path=root/('launch.json' if args.name in ('school','zh') else 'launch-'+args.name+'.json')
    entry=prepare(root,args.arms,stage,launch_path)
    state={'pid':os.getpid(),'at':time.time(),'status':'deploying','arms':{}};write(state_path,state)
    children={}
    for arm in args.arms:
        hold=stage/'holds'/(arm+'.json');write(hold,{'owner':os.getpid()})
        directory=root/'arms'/arm;old=read(launch_path)['workers'][arm]
        stopped=False;deadline=time.monotonic()+5400
        state['arms'][arm]={'phase':'waiting_safe_boundary','old_pid':old};write(state_path,state)
        try:
            while alive(old):
                if (root/'USER-STOP.json').exists():raise RuntimeError('user_stop')
                current=workers(directory,old)
                if any(x['zero'] for x in current):
                    proc=process(old);assert str(root) in proc[2] and ' arm ' in (' '+proc[2]+' ')
                    os.kill(old,signal.SIGSTOP);stopped=True;break
                if time.monotonic()>deadline:raise TimeoutError('safe boundary not reached')
                time.sleep(2)
            while any(not x['zero'] for x in workers(directory,old)):
                if (root/'USER-STOP.json').exists():raise RuntimeError('user_stop')
                if time.monotonic()>deadline:raise TimeoutError('in-flight episodes not drained')
                time.sleep(2)
            for item in workers(directory,old):
                assert item['zero'];os.kill(item['pid'],signal.SIGTERM)
            for _ in range(100):
                if not workers(directory,old):break
                time.sleep(.1)
            assert not workers(directory,old)
            if alive(old):
                os.kill(old,signal.SIGTERM)
                if stopped:os.kill(old,signal.SIGCONT);stopped=False
                for _ in range(100):
                    if not alive(old):break
                    time.sleep(.1)
                assert not alive(old)
            manifest=reconcile(root,arm,stage)
            with (stage/(arm+'-replay.log')).open('xb') as log:
                child=subprocess.Popen([sys.executable,'-u',str(entry),'arm','--root',str(root),'--arm',arm],
                    stdin=subprocess.DEVNULL,stdout=log,stderr=log,start_new_session=True)
            time.sleep(1);assert child.poll() is None,'new coordinator exited; inspect isolated log'
            children[arm]=child
            launch=read(launch_path);launch['workers'][arm]=child.pid
            launch.setdefault('worker_entry',{})[arm]=str(entry)
            if args.name=='zh':launch['active_entry']=str(entry)
            write(launch_path,launch)
            state['arms'][arm].update(phase='engineering_replay_running',new_pid=child.pid,
                failed_attempts_archived=len(manifest['engineering_rerun']),retained_train=len(manifest['train']['retained']))
            write(state_path,state)
        except BaseException as error:
            state['arms'][arm].update(phase='isolated_requires_review',error=type(error).__name__+': '+str(error));write(state_path,state)
            if stopped and alive(old):os.kill(old,signal.SIGCONT)
            # Keep hold when recovery is uncertain; never resume unguarded skips.
            continue
        hold.unlink()
    state['status']='migration_checked';write(state_path,state)
    while any(p.poll() is None for p in children.values()):time.sleep(5)

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--root',type=Path,required=True)
    p.add_argument('--name',choices=['school','cube1','cube2','zh'],required=True)
    p.add_argument('--arms',nargs='+',required=True);p.add_argument('--resume-waiting',action='store_true');main(p.parse_args())
