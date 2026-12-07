"""Sequential, per-arm protocol correction with immutable old evidence."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import signal
import subprocess
import sys
import time


def read(path):
    return json.loads(path.read_text())


def write(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_name(path.name+'.'+str(os.getpid())+'.tmp')
    temp.write_text(json.dumps(value, indent=2))
    temp.replace(path)


def alive(pid):
    path = Path('/proc')/str(pid)/'stat'
    if not path.exists():
        return False
    text = path.read_text()
    return text[text.rfind(')')+2:].split()[0] != 'Z'


def workers(armroot, coordinator):
    found = []
    for marker in armroot.rglob('worker.json'):
        value = read(marker)
        pid = value['pid']
        if value.get('coordinator_pid') != coordinator or not alive(pid):
            continue
        case = marker.parent
        argv = (Path('/proc')/str(pid)/'cmdline').read_bytes().replace(b'\0', b' ').decode()
        if str(case/'execution.json') not in argv:
            continue
        parked = False
        queue = case/'admission-wait.json'
        if queue.exists():
            q = read(queue)
            parked = (q.get('waiting') is True and q.get('model_requests') == 0
                      and q.get('agent_gui_actions') == 0 and not (case/'model').exists()
                      and not (case/'episode').exists()
                      and not (case/'worker-result.json').exists()
                      and not (case/'provisioning-result.json').exists())
        found.append({'pid': pid, 'case': case, 'parked_zero_start': parked})
    return found


def move_inside(root, source, destination):
    if not source.resolve().is_relative_to(root.resolve()) or not destination.resolve().is_relative_to(root.resolve()):
        raise ValueError('archive must remain inside experiment root')
    if destination.exists():
        raise ValueError('archive destination already exists')
    destination.parent.mkdir(parents=True, exist_ok=True)
    source.rename(destination)


def reconcile(root, arm, stage):
    armroot = root/'arms'/arm
    archive = stage/'invalidated'/arm
    archive.mkdir(parents=True, exist_ok=False)
    train = armroot/'train'
    for name in ['status.json', 'config.json', 'tasks.json']:
        if (train/name).exists():
            shutil.copyfile(train/name, archive/('train-'+name))
    if (armroot/'heldout/results.json').exists():
        shutil.copyfile(armroot/'heldout/results.json', archive/'heldout-results.json')
    cfg = read(stage/'prepared'/(arm+'.json'))
    cfg['allow_live'] = True
    initial = {'graph':cfg['graph'], 'task_experiences':[],
               'collaboration_experiences':[], 'training_task_ids':[]}
    initial_id = 'v-'+hashlib.sha256(json.dumps(initial, sort_keys=True,
                         ensure_ascii=False, separators=(',', ':'), allow_nan=False).encode()).hexdigest()
    manifest = {'schema_version':1, 'at':time.time(), 'arm':arm, 'train':None, 'heldout':None,
                'invalidated_protocol':[], 'invalidated_derived':[], 'never_started':[]}
    for split in ['train', 'heldout']:
        out = armroot/split
        reuse = {'schema_version':1, 'root':str(root.resolve()),
                 'archive':str((archive/split).resolve()), 'retained':{}}
        if not out.exists():
            manifest[split] = reuse
            continue
        for case in sorted(out.glob('task-*')):
            if not re.fullmatch(r'task-\d{4}', case.name):
                continue
            execution = read(case/'execution.json')
            task_id = execution['task']['task_id']
            result_file = next((name for name in ['episode/result.json','provisioning-result.json']
                                if (case/name).exists()), None)
            if result_file is None:
                marker = case/'admission-wait.json'
                zero = (marker.exists() and read(marker).get('waiting') is True
                        and not (case/'model').exists() and not (case/'episode').exists())
                if zero:
                    move_inside(root, case, archive/'zero-start'/split/case.name)
                    manifest['never_started'].append(task_id)
                    continue
                # Preserve an unknown exited attempt as engineering failure. Never
                # silently replay a possibly paid request outside the authorized protocol redo.
                result = {'task_id':task_id, 'arm':arm, 'split':split,
                          'official_score':None, 'status':'engineering_failure',
                          'actions':None, 'requests':None, 'actual_requests':None, 'cost':None,
                          'version_id':execution['version']['version_id'],
                          'error':'exited attempt lacks final receipt; preserved without replay'}
                result_file = 'provisioning-result.json'
                write(case/result_file, result)
            result = read(case/result_file)
            if result['status'] == 'paused':
                raise ValueError('explicit user pause requires reconciliation, not automatic replay')
            if result['status'] == 'model_protocol_failure':
                move_inside(root, case, archive/'protocol-failure'/split/case.name)
                manifest['invalidated_protocol'].append(task_id)
                continue
            if result['status'] != 'engineering_failure' and execution['version']['version_id'] != initial_id:
                move_inside(root, case, archive/'derived-version'/split/case.name)
                manifest['invalidated_derived'].append(task_id)
                continue
            names = ['execution.json', result_file]
            if (case/'episode/trajectory.json').exists():
                names.append('episode/trajectory.json')
            reuse['retained'][task_id] = {'case':str(case.resolve()), 'result_file':result_file,
                'sha256':{n:hashlib.sha256((case/n).read_bytes()).hexdigest() for n in names}}
        manifest[split] = reuse
    # Every old candidate and its validation remains audit-only. Rebuild learning
    # chronologically from retained/replayed raw trajectories under the fixed code.
    for path in [train/'registry', *train.glob('update-*'), *armroot.glob('evaluation*')]:
        if path.exists():
            relative = path.relative_to(armroot)
            move_inside(root, path, archive/'derived-state'/relative)
    write(armroot/'protocol-v3-reconciliation.json', manifest)
    return manifest


def main(args):
    root = args.root.resolve()
    stage = root/'maintenance/protocol-v3'
    source = read(stage/'source-freeze.json')['new_source']
    hold_dir = stage/'holds'
    receipt = {'pid':os.getpid(), 'at':time.time(), 'status':'deploying', 'arms':{}}
    state_path = stage/('migration-'+args.name+'.json')
    launch_path = root/('launch.json' if args.name=='school' else 'launch-'+args.name+'.json')
    children = {}
    for arm in args.arms:
        if (root/'USER-STOP.json').exists():
            receipt['status']='user_stopped'
            write(state_path, receipt)
            return
        armroot = root/'arms'/arm
        old = read(armroot/'coordinator.json')['pid']
        hold = hold_dir/(arm+'.json')
        write(hold, {'owner':os.getpid(), 'at':time.time(), 'reason':'protocol-v3 safe boundary'})
        receipt['arms'][arm]={'old_pid':old, 'phase':'waiting_next_zero_start_boundary'}
        write(state_path, receipt)
        stopped = False
        deadline = time.monotonic()+3600
        try:
            while alive(old):
                if (root/'USER-STOP.json').exists():
                    raise RuntimeError('user_stop')
                current = workers(armroot, old)
                if any(w['parked_zero_start'] for w in current):
                    argv=(Path('/proc')/str(old)/'cmdline').read_bytes().decode(errors='replace')
                    if str(root) not in argv or arm not in argv:
                        raise ValueError('coordinator identity mismatch')
                    os.kill(old, signal.SIGSTOP)
                    stopped = True
                    break
                if time.monotonic()>=deadline:
                    raise TimeoutError('no safe coordinator boundary before migration deadline')
                time.sleep(2)
            receipt['arms'][arm]['phase']='draining_existing_episodes'
            write(state_path, receipt)
            while True:
                active=workers(armroot, old)
                if not any(not w['parked_zero_start'] for w in active):
                    break
                if (root/'USER-STOP.json').exists():
                    raise RuntimeError('user_stop')
                if time.monotonic()>=deadline:
                    raise TimeoutError('active episodes still running; not killed or replayed')
                time.sleep(2)
            for item in workers(armroot, old):
                if not item['parked_zero_start']:
                    raise ValueError('nonzero-start worker still alive')
                os.kill(item['pid'], signal.SIGTERM)
            for _ in range(100):
                if not workers(armroot, old):
                    break
                time.sleep(.1)
            if workers(armroot, old):
                raise RuntimeError('zero-start workers did not exit')
            if alive(old):
                os.kill(old, signal.SIGTERM)
                if stopped:
                    os.kill(old, signal.SIGCONT)
                    stopped=False
                for _ in range(100):
                    if not alive(old):
                        break
                    time.sleep(.1)
                if alive(old):
                    raise RuntimeError('drained old coordinator did not exit')
            manifest=reconcile(root, arm, stage)
            with (stage/(arm+'-replay.log')).open('xb') as log:
                p=subprocess.Popen([sys.executable,'-u',str(root/'launch-protocol-v3.py'),
                      'arm','--root',str(root),'--arm',arm],stdin=subprocess.DEVNULL,
                      stdout=log,stderr=log,start_new_session=True)
            children[arm]=p
            time.sleep(.8)
            if p.poll() is not None:
                raise RuntimeError('new coordinator exited: '+(stage/(arm+'-replay.log')).read_text()[-800:])
            receipt['arms'][arm].update(phase='new_protocol_replay_running', new_pid=p.pid,
                  invalidated_protocol=len(manifest['invalidated_protocol']),
                  invalidated_derived=len(manifest['invalidated_derived']),
                  retained_train=len(manifest['train']['retained']))
            launch=read(launch_path)
            launch['workers'][arm]=p.pid
            launch.setdefault('worker_sources',{})[arm]=source
            launch.setdefault('worker_runtime',{})[arm]=str(stage/'runtime')
            launch.setdefault('worker_entry',{})[arm]=str(root/'launch-protocol-v3.py')
            write(launch_path, launch)
            write(state_path, receipt)
        except BaseException as error:
            receipt['arms'][arm].update(phase='migration_failed_isolated', error=type(error).__name__+': '+str(error)[:1200])
            write(state_path, receipt)
            if stopped and alive(old):
                os.kill(old, signal.SIGCONT)
            if str(error)=='user_stop':
                receipt['status']='user_stopped'
                write(state_path, receipt)
                return
        finally:
            if hold.exists() and read(hold).get('owner')==os.getpid():
                hold.unlink()
    receipt['status']='handover_complete' if all(v['phase']=='new_protocol_replay_running' for v in receipt['arms'].values()) else 'partial_handover_requires_review'
    write(state_path, receipt)
    launch=read(launch_path)
    launch['previous_supervisor_pid']=launch.get('pid')
    launch['pid']=os.getpid()
    launch['protocol_migration']=str(state_path)
    write(launch_path, launch)
    exits={}
    while len(exits)<len(children):
        for arm,p in children.items():
            if arm not in exits and p.poll() is not None:
                exits[arm]={'code':p.returncode,'at':time.time()}
                write(stage/('worker-exits-'+args.name+'.json'),exits)
        time.sleep(2)


if __name__=='__main__':
    p=argparse.ArgumentParser()
    p.add_argument('--root',type=Path,required=True)
    p.add_argument('--name',choices=['school','cube1','cube2'],required=True)
    p.add_argument('--arms',nargs='+',required=True)
    main(p.parse_args())
