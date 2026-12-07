"""Drain old workers at a provably pre-boot boundary; retain all scored tasks."""
import datetime
import fcntl
import hashlib
import json
import os
from pathlib import Path
import signal
import subprocess
import sys
import time

ROOT=Path('/data/share/lizh639/jz-live-validation-20261104/osworld-six-qwen-20261107')
STAGE=ROOT/'maintenance/official-integration'
PY='/data/share/lizh639/gui-seed-selection-20261030/environments/osworld/yz/.venv/bin/python'


def read(path):return json.loads(path.read_text())
def write(path,value):
    temp=path.with_suffix(path.suffix+'.tmp');temp.write_text(json.dumps(value,indent=2));temp.replace(path)
def now():return datetime.datetime.now(datetime.timezone.utc).isoformat()
def alive(pid):
    try:return (Path('/proc')/str(pid)/'stat').read_text().split(') ')[1][0]!='Z'
    except FileNotFoundError:return False
def command(pid):
    try:return (Path('/proc')/str(pid)/'cmdline').read_bytes().replace(b'\0',b' ').decode()
    except FileNotFoundError:return ''
def stop():
    if (ROOT/'USER-STOP.json').exists():raise RuntimeError('user_stop')


def preboot_boundary(armroot, tasks):
    path=armroot/'train/status.json'
    if not path.exists():return None
    report=read(path);count=len(report['results'])
    if count>=len(tasks):return None  # End-of-stream/heldout needs separate reconciliation.
    if [r['task_id'] for r in report['results']]!=[t['task_id'] for t in tasks[:count]]:
        raise RuntimeError('result order differs from frozen manifest')
    if report['status']!='running' or any(r['status']=='paused' for r in report['results']):return None
    case=armroot/'train'/('task-%04d'%(count+1))
    if not case.is_dir() or (case/'episode').exists() or (case/'provisioning-result.json').exists():return None
    # Old _run_owned creates its model directory, then blocks in DesktopEnv
    # construction. Both old boot slots are held externally before this check.
    for p in case.rglob('*'):
        if not p.is_file():continue
        if p.suffix=='.png' or p.name.startswith('request-'):return None
        if p.suffix=='.jsonl' and p.stat().st_size:return None
    return count,case,report


def main():
    owner=(STAGE/'handover.lock').open('a');fcntl.flock(owner,fcntl.LOCK_EX|fcntl.LOCK_NB)
    stop()
    assert read(STAGE/'official-smoke.json')['status']=='passed'
    assert all(r['code']==0 for r in read(STAGE/'offline-tests.json'))
    plan=read(STAGE/'prepared/plan.json');oldplan=read(ROOT/'prepared/plan.json')
    assert plan['tasks']==oldplan['tasks']
    sys.path.insert(0,str(STAGE/'runtime'))
    from additive.prepare import verify_prepared
    verify_prepared(STAGE/'prepared')
    original=read(ROOT/'launch.json');workers=original['workers']
    if (STAGE/'handover-state.json').exists():raise RuntimeError('existing handover; inspect rather than replay')
    for pid in workers.values():
        if not alive(pid) or str(ROOT) not in command(pid) or 'additive.launch arm' not in command(pid):
            raise RuntimeError('old worker ownership changed')
    state={'status':'deploying','phase':'acquiring_boot_admission','pid':os.getpid(),'started':now(),
           'old_source':oldplan['source_sha256'],'new_source':plan['source_sha256'],
           'upstream_commit':read(STAGE/'official-pin.json')['upstream_commit'],
           'original_launch':original,'arms':{},'preserve_results':True,'preserve_ledger':True}
    write(STAGE/'handover-state.json',state);write(ROOT/'maintenance/protocol-migration.json',state)
    gates=[];new_processes={}
    try:
        # This stops admission only for the old runtime's next clean VM.
        # Existing desktops and their in-flight model/GUI work continue normally.
        until=time.monotonic()+900
        for slot in range(2):
            gate=open('/tmp/jz-osworld-cpu-boot-%s.lock'%slot,'a')
            while True:
                stop()
                try:fcntl.flock(gate,fcntl.LOCK_EX|fcntl.LOCK_NB);break
                except BlockingIOError:
                    if time.monotonic()>until:gate.close();raise TimeoutError('old boot slots busy')
                    time.sleep(2)
            gates.append(gate)
        state['phase']='waiting_for_task_boundaries';write(STAGE/'handover-state.json',state)
        write(ROOT/'maintenance/protocol-migration.json',state)
        train=[t for t in plan['tasks'] if t['split']=='train']
        until=time.monotonic()+9000
        while len(state['arms'])<len(workers):
            stop()
            if time.monotonic()>until:raise TimeoutError('bounded handover wait elapsed; healthy workers retained')
            for arm,pid in workers.items():
                if arm in state['arms']:continue
                armroot=ROOT/'arms'/arm
                boundary=preboot_boundary(armroot,train)
                if boundary is None:continue
                if not alive(pid) or 'additive.launch arm' not in command(pid):
                    raise RuntimeError('worker exited before verified boundary: '+arm)
                os.kill(pid,signal.SIGSTOP)
                stopped_pid=True
                try:
                    confirmed=preboot_boundary(armroot,train)
                    if confirmed is None or confirmed[0]!=boundary[0]:
                        os.kill(pid,signal.SIGCONT);stopped_pid=False;continue
                    count,case,report=confirmed
                    # No model request, screenshot, episode state or GUI action
                    # exists in this pending case. Prior results are committed.
                    os.kill(pid,signal.SIGTERM);os.kill(pid,signal.SIGCONT);stopped_pid=False
                    deadline=time.monotonic()+15
                    while alive(pid) and time.monotonic()<deadline:time.sleep(.2)
                    if alive(pid):raise RuntimeError('old worker failed to exit at boundary')
                    archive=armroot/'preboot-handover-archive';archive.mkdir(exist_ok=False)
                    case.rename(archive/case.name)
                    evidence={'at':now(),'old_pid':pid,'completed_before_switch':count,
                              'next_task_id':train[count]['task_id'],'first_new_task_index':count+1,
                              'old_source':oldplan['source_sha256'],'new_source':plan['source_sha256'],
                              'zero_requests_and_gui_in_archived_case':True,'old_results_retained':True}
                    write(armroot/'source-handover.json',evidence)
                    env=dict(os.environ,PYTHONPATH=str(STAGE/'runtime')+':'+str(STAGE/'runtime/yz_source')+':'+str(STAGE/'OSWorld-official'),
                             PATH=str(Path(PY).parent)+':'+os.environ['PATH'])
                    with (ROOT/(arm+'-official.log')).open('x') as log:
                        process=subprocess.Popen([PY,'-u',str(STAGE/'resume_official_arm.py'),'--root',str(ROOT),
                            '--stage',str(STAGE),'--arm',arm],cwd=STAGE/'OSWorld-official',env=env,
                            stdin=subprocess.DEVNULL,stdout=log,stderr=subprocess.STDOUT,start_new_session=True)
                    new_processes[arm]=process
                    state['arms'][arm]={**evidence,'pid':process.pid,'status':'started'}
                    launch=read(ROOT/'launch.json');launch['workers'][arm]=process.pid
                    launch.setdefault('worker_sources',{})[arm]=plan['source_sha256']
                    launch.setdefault('worker_runtime',{})[arm]=str(STAGE/'runtime')
                    launch.setdefault('worker_environment',{})[arm]=str(STAGE/'OSWorld-official')
                    launch['handover_pid']=os.getpid();write(ROOT/'launch.json',launch)
                    write(STAGE/'handover-state.json',state);write(ROOT/'maintenance/protocol-migration.json',state)
                    ready=time.monotonic()+20
                    while not (armroot/'official-runtime.json').exists() and process.poll() is None and time.monotonic()<ready:
                        time.sleep(.2)
                    if process.poll() is not None or not (armroot/'official-runtime.json').exists():
                        raise RuntimeError('replacement worker did not reach validated resume: '+arm)
                    receipt=read(armroot/'official-runtime.json')
                    if receipt['source_sha256']!=plan['source_sha256'] or receipt['pid']!=process.pid:
                        raise RuntimeError('replacement worker source/identity mismatch')
                    state['arms'][arm]['status']='validated_resume'
                finally:
                    if stopped_pid and alive(pid):os.kill(pid,signal.SIGCONT)
            time.sleep(2)
        state.update(status='completed',phase='six_workers_on_official',completed=now())
        write(STAGE/'handover-state.json',state);write(ROOT/'maintenance/protocol-migration.json',state)
    except BaseException as error:
        state.update(status='needs_reconciliation',error=type(error).__name__+': '+str(error),at=now())
        write(STAGE/'handover-state.json',state);write(ROOT/'maintenance/protocol-migration.json',state)
        raise
    finally:
        for gate in gates:gate.close()
    # Record actual child exits. No group failure stops or retries another group.
    launch=read(ROOT/'launch.json');launch['legacy_manager_pid']=launch['pid'];launch['pid']=os.getpid()
    write(ROOT/'launch.json',launch)
    write(STAGE/'worker-exits.json',{arm:process.wait() for arm,process in new_processes.items()})


if __name__=='__main__':main()
