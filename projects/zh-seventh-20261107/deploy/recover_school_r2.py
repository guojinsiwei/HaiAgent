"""One bounded recovery of the proven zero-start ZH handover race."""
import hashlib
import json
import os
from pathlib import Path
import signal
import subprocess
import time

ROOT = Path('/data/share/lizh639/jz-live-validation-20261104/lite-osworld-solver-glm-20261107/maintenance/zh')
SOURCE = '1a02f242e0ef2d6c35d412d59c676ae1bd2ee30eea56220970153ad5504a5273'

def read(p):return json.loads(p.read_text())
def write(p,v):
    q=p.with_name(p.name+'.tmp');q.write_text(json.dumps(v,indent=2));q.replace(p)
def process(pid):
    try:
        fields=Path('/proc/%d/stat'%pid).read_text().split(') ',1)[1].split()
        return {'state':fields[0],'start':fields[19],
                'cmd':Path('/proc/%d/cmdline'%pid).read_bytes().split(b'\0')}
    except FileNotFoundError:return None
def live(pid,start):
    p=process(pid)
    return p is not None and p['start']==start and p['state'] not in ('Z','X')
def finish(pid,start):
    if live(pid,start):os.kill(pid,signal.SIGTERM)
    for _ in range(100):
        if not live(pid,start):return
        time.sleep(.1)
    raise RuntimeError('verified zero-start process did not terminate')

def zero_start(case):
    worker=read(case/'worker.json');guard=read(case/'r2-zero-start.json')
    assert guard['pid']==worker['pid'] and guard['model_requests']==guard['agent_gui_actions']==0
    assert guard['waiting'] is True
    assert not (case/'model').exists() and not (case/'episode').exists()
    assert not (case/'worker-result.json').exists()
    error=read(case/'provisioning-result.json') if (case/'provisioning-result.json').exists() else None
    if error is not None:
        assert error['official_score'] is None and error['error']=='episode_process_exit_-15'
    p=process(worker['pid'])
    if p and p['state'] not in ('Z','X'):
        assert str(ROOT).encode() in p['cmd'] and str(case/'execution.json').encode() in p['cmd']
    return worker,p

def main():
    root=ROOT;shared=root.parent.parent
    assert not (shared/'USER-STOP.json').exists() and not (root/'USER-STOP.json').exists()
    recovery=root/'r2-race-recovery'
    assert not recovery.exists(), 'inspect prior recovery instead of repeating it'
    handover=read(root/'r2-handover.json')
    assert handover['status']=='handover_requires_review'
    assert handover['error']=='RuntimeError: worker PID identity changed'
    driver=process(handover['pid']);assert driver is None or driver['state'] in ('Z','X')
    launch=read(root/'launch.json');old=launch['workers']['full'];oldproc=process(old)
    assert oldproc and str(root).encode() in oldproc['cmd'] and b'arm' in oldproc['cmd']
    train=root/'arms/full/train';status=read(train/'status.json')
    assert len(status['results'])==4 and not status['updates']
    registry=read(train/'registry/registry.json')
    assert not registry['candidates'] and not registry['training_trajectories']
    assert len(registry['versions'])==1
    retained=[]
    for i,row in enumerate(status['results'][:2],1):
        path=train/('task-%04d'%i)/'episode/result.json'
        raw=read(path)
        assert all(raw.get(k)==v for k,v in row.items() if k not in ('skip_kind','runtime_source'))
        retained.append({'path':str(path),'sha256':hashlib.sha256(path.read_bytes()).hexdigest()})
    cases=[train/('task-%04d'%i) for i in range(3,7)]
    assert sorted(p.name for p in train.glob('task-*'))==['task-%04d'%i for i in range(1,7)]
    for case in cases:zero_start(case)
    settings=read(root/'settings-r2.json');plan=read(root/'prepared-r2/plan.json')
    assert plan['source_sha256']==SOURCE
    assert read(root/'prepared/full.json')==read(root/'prepared-r2/full.json')
    recovery.mkdir()
    (recovery/'status-before.json').write_bytes((train/'status.json').read_bytes())
    (recovery/'launch-before.json').write_bytes((root/'launch.json').read_bytes())
    (recovery/'handover-before.json').write_bytes((root/'r2-handover.json').read_bytes())
    write(recovery/'receipt.json',{'status':'validated_zero_start_only','retained':retained,'at':time.time()})
    os.kill(old,signal.SIGSTOP)
    for _ in range(30):
        p=process(old)
        if p and p['start']==oldproc['start'] and p['state']=='T':break
        time.sleep(.1)
    else:raise RuntimeError('old coordinator did not pause')
    for case in cases:
        worker,p=zero_start(case)
        if p and p['state'] not in ('Z','X'):finish(worker['pid'],p['start'])
    os.kill(old,signal.SIGTERM);os.kill(old,signal.SIGCONT)
    for _ in range(100):
        if not live(old,oldproc['start']):break
        time.sleep(.1)
    else:raise RuntimeError('old coordinator did not exit')
    archive=recovery/'zero-start-attempts';archive.mkdir()
    for case in cases:
        zero_start(case)
        assert case.resolve().parent==train.resolve()
        case.rename(archive/case.name)
    status['results']=status['results'][:2]
    for row in status['results']:row['runtime_source']=launch['source_sha256']
    status['status']='running';write(train/'status.json',status)
    env=dict(os.environ,PYTHONPATH=os.pathsep.join(settings['pythonpath']),PYTHONUNBUFFERED='1',
             CUDA_VISIBLE_DEVICES='',NVIDIA_VISIBLE_DEVICES='void')
    python='/data/share/lizh639/jz-live-validation-20261104/cua-lite-integration-20261107/env/bin/python'
    cmd=[python,'/data/share/lizh639/cm-live-validation-20261103/run_with_credential.py',python,'-u',
         str(root/'launch_zh_r2.py'),'arm','--root',str(root),'--arm','full','--resume']
    with (root/'full-r2-recovered.log').open('xb') as log:
        child=subprocess.Popen(cmd,env=env,cwd=root,stdin=subprocess.DEVNULL,stdout=log,stderr=log,start_new_session=True)
    time.sleep(2)
    if child.poll() is not None:raise RuntimeError('r2 coordinator exited; inspect log before further action')
    launch.update(workers={'full':child.pid},source_sha256=SOURCE,settings=settings,
                  previous_manager_pid=launch['pid'],pid=child.pid,active_entry=str(root/'launch_zh_r2.py'))
    write(root/'launch.json',launch)
    receipt={'status':'r2_running','new_coordinator':child.pid,'source_sha256':SOURCE,
             'retained_results':2,'zero_start_attempts_archived':4,'retained':retained,'at':time.time()}
    write(recovery/'receipt.json',receipt)
    write(root/'r2-handover.json',dict(handover,**receipt,previous_error=handover['error'],recovery=str(recovery)))
    (root/'R2-ZERO-START-HOLD.json').unlink()
    print(json.dumps(receipt))

if __name__=='__main__':main()
