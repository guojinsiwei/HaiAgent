"""Preserve each existing stream; replace only coordinators with zero-start queues."""
import fcntl
import json
import os
from pathlib import Path
import shutil
import signal
import subprocess
import sys
import time

root=Path(sys.argv[1]).resolve();stage=root/'maintenance/low-concurrency-20261107'
def read(p):return json.loads(p.read_text())
def dead(pid):
    p=Path('/proc/'+str(pid)+'/stat')
    if not p.exists():return True
    text=p.read_text();return text[text.rfind(')')+2:].split()[0]=='Z'
def write(p,v):
    p.parent.mkdir(parents=True,exist_ok=True);tmp=p.with_suffix(p.suffix+'.new')
    tmp.write_text(json.dumps(v,indent=2));tmp.replace(p)
assert os.environ.get('SUZ_API_KEY')
assert read(root/'capacity-admission.json')['paused']
assert read(root/'infrastructure-admission.json')['max_desktops']==2
assert len(read(stage/'resume-tests.json')['checks'])==6
assert read(stage/'admission-test.json')['peak']==2
assert read(stage/'cpu-terminal-proof.json')['native_terminated'] is True
lock=(stage/'handover.lock').open('a');fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
receipt={'pid':os.getpid(),'at':time.time(),'status':'deploying','arms':{},'host_sysctl_changed':False}
write(stage/'handover.json',receipt)
shutil.copyfile(stage/'launch.py',root/'launch-low2.py')
shutil.copyfile(stage/'admission.py',root/'admission.py')
python=str(root.parent/'cua-lite-integration-20261107/env/bin/python')
environment=dict(os.environ,CUDA_VISIBLE_DEVICES='',NVIDIA_VISIBLE_DEVICES='void',PYTHONUNBUFFERED='1')
processes={}
for arm in read(root/'prepared/plan.json')['arms']:
    if (root/'USER-STOP.json').exists():raise RuntimeError('user_stop')
    armroot=root/'arms'/arm;old=read(armroot/'coordinator.json')['pid']
    argv=Path('/proc/'+str(old)+'/cmdline')
    assert argv.exists() and str(root) in argv.read_bytes().decode(errors='replace')
    # Freeze only this already-queued coordinator while reconciling its files.
    os.kill(old,signal.SIGSTOP)
    children=[];cases=[];committed=None
    try:
        saved=(armroot/'train/status.json').read_bytes();report=json.loads(saved)
        committed=len(report['results'])
        for case in sorted((armroot/'train').glob('task-*')):
            if int(case.name.split('-')[1])<=committed:continue
            marker=read(case/'admission-wait.json')
            assert marker['waiting'] and marker['model_requests']==marker['agent_gui_actions']==0
            assert not (case/'model').exists() and not (case/'episode').exists()
            assert not (case/'worker-result.json').exists() and not (case/'provisioning-result.json').exists()
            pid=read(case/'worker.json')['pid'];cmd=Path('/proc/'+str(pid)+'/cmdline')
            assert cmd.exists() and str(case/'execution.json') in cmd.read_bytes().decode(errors='replace')
            children.append(pid);cases.append(case)
        assert cases,'no safe queued boundary'
        write(stage/arm/'before.json',dict(old_pid=old,retained_results=committed,
              queued_worker_pids=children,queued_cases=[str(c) for c in cases],status=report))
        for pid in children:os.kill(pid,signal.SIGTERM)
        for _ in range(50):
            if all(dead(p) for p in children):break
            time.sleep(.1)
        assert all(dead(p) for p in children)
        archive=stage/arm/'queued-zero-start';archive.mkdir(parents=True,exist_ok=False)
        for case in cases:
            assert case.resolve().is_relative_to(root)
            case.rename(archive/case.name)
        assert (armroot/'train/status.json').read_bytes()==saved
        os.kill(old,signal.SIGTERM);os.kill(old,signal.SIGCONT)
        for _ in range(50):
            if dead(old):break
            time.sleep(.1)
        assert dead(old)
    except BaseException:
        if Path('/proc/'+str(old)).exists():os.kill(old,signal.SIGCONT)
        raise
    with (stage/(arm+'-resume.log')).open('x') as log:
        p=subprocess.Popen([python,'-u',str(root/'launch-low2.py'),'arm','--resume',
            '--root',str(root),'--arm',arm],env=environment,stdin=subprocess.DEVNULL,
            stdout=log,stderr=subprocess.STDOUT,start_new_session=True)
    time.sleep(.5);assert p.poll() is None,(arm,(stage/(arm+'-resume.log')).read_text()[-1200:])
    processes[arm]=p
    receipt['arms'][arm]={'old_pid':old,'new_pid':p.pid,'retained_results':committed,
                         'requeued_never_started_cases':[c.name for c in cases]}
    write(stage/'handover.json',receipt)
    launch=read(root/'launch.json');launch['workers'][arm]=p.pid
    launch['handover_state']='low2_sequential_resume';write(root/'launch.json',launch)

launch=read(root/'launch.json');launch['previous_manager_pid']=launch['pid'];launch['pid']=os.getpid()
launch.update(live_desktop_concurrency=2,episode_request_slots=12,admission='FIFO before native reset/model startup',
              handover_state='completed',host_sysctl_changed=False)
write(root/'launch.json',launch)
gate=read(root/'capacity-admission.json');gate.update(paused=False,at=time.time(),
    reason='user selected two desktops; real native terminal reward and FIFO/resume preflights passed')
write(root/'capacity-admission.json',gate)
receipt.update(status='completed',at=time.time(),live_desktop_concurrency=2)
write(stage/'handover.json',receipt);print(json.dumps(receipt),flush=True)
exited={}
while len(exited)<len(processes):
    for arm,p in processes.items():
        code=p.poll()
        if code is not None and arm not in exited:
            exited[arm]={'code':code,'at':time.time()};write(stage/'worker-exits.json',exited)
    time.sleep(2)
