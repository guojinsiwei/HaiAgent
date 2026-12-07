"""Recover the audited ZH-only handover exit race; never replay begun work."""
import json
import os
from pathlib import Path
import signal
import subprocess
import sys
import time

ROOT=Path('/mnt/lizh639/jz-webarena-lite-20261107/solver-seed/maintenance/zh')
def read(p):return json.loads(p.read_text())
def write(p,v):
    q=p.with_name(p.name+'.tmp');q.write_text(json.dumps(v,indent=2));q.replace(p)
def alive(pid):
    try:return Path('/proc/%s/stat'%pid).read_text().split(') ',1)[1].split()[0]!='Z'
    except FileNotFoundError:return False


def main():
    root=ROOT
    launch=read(root/'launch.json');old=launch['workers']['full']
    assert old==1216861 and alive(old)
    cmd=Path('/proc/%d/cmdline'%old).read_bytes().split(b'\0')
    assert str(root).encode() in cmd and b'arm' in cmd
    train=root/'arms/full/train';status=read(train/'status.json')
    assert len(status['results'])==4
    state=read(root/'r2-handover.json')
    assert state['status']=='handover_requires_review' and 'worker PID identity changed' in state['error']
    assert not read(train/'registry/registry.json')['candidates']
    assert not read(train/'registry/registry.json')['training_trajectories']
    cases=[train/('task-%04d'%n) for n in range(3,7)]
    proof=[]
    for case in cases:
        marker=read(case/'r2-zero-start.json');worker=read(case/'worker.json')
        assert marker['pid']==worker['pid'] and marker['model_requests']==marker['agent_gui_actions']==0
        assert not (case/'model').exists() and not (case/'episode').exists()
        if alive(worker['pid']):
            cmd=Path('/proc/%d/cmdline'%worker['pid']).read_bytes().split(b'\0')
            assert str(root).encode() in cmd and str(case/'execution.json').encode() in cmd
        proof.append(dict(case=str(case),pid=worker['pid'],was_alive=alive(worker['pid']),marker=marker))
    archive=root/'r2-exit-race-audit';archive.mkdir()
    (archive/'status-before.json').write_bytes((train/'status.json').read_bytes())
    (archive/'handover-before.json').write_bytes((root/'r2-handover.json').read_bytes())
    write(archive/'zero-start-proof.json',proof)
    os.kill(old,signal.SIGSTOP)
    for item in proof:
        if item['was_alive']:os.kill(item['pid'],signal.SIGTERM)
    for _ in range(100):
        if not any(alive(item['pid']) for item in proof):break
        time.sleep(.1)
    assert not any(alive(item['pid']) for item in proof)
    os.kill(old,signal.SIGTERM);os.kill(old,signal.SIGCONT)
    for _ in range(100):
        if not alive(old):break
        time.sleep(.1)
    assert not alive(old)
    for case in cases:case.rename(archive/case.name)
    status['results']=status['results'][:2]
    for index,row in enumerate(status['results'],1):
        result=read(train/('task-%04d'%index)/'provisioning-result.json')
        assert all(row.get(k)==v for k,v in result.items())
        row['runtime_source']=launch['source_sha256']
    write(train/'status.json',status)
    settings=read(root/'settings-r2.json');env=dict(os.environ,PYTHONPATH=os.pathsep.join(settings['pythonpath']))
    with (root/'full-r2.log').open('xb') as log:
        child=subprocess.Popen([sys.executable,'-u',str(root/'launch_zh_r2.py'),'arm',
             '--root',str(root),'--arm','full','--resume'],env=env,stdin=subprocess.DEVNULL,
             stdout=log,stderr=log,start_new_session=True)
    time.sleep(1)
    assert child.poll() is None, (root/'full-r2.log').read_text()[-1200:]
    source=read(root/'prepared-r2/plan.json')['source_sha256']
    launch.update(pid=os.getpid(),previous_manager_pid=launch['pid'],workers={'full':child.pid},
                  source_sha256=source,settings=settings,active_entry=str(root/'launch_zh_r2.py'))
    write(root/'launch.json',launch)
    state.update(status='r2_running_after_exit_race_repair',new_coordinator=child.pid,
        source_sha256=source,retained=2,zero_start_requeued=[3,4,5,6],pid=os.getpid(),at=time.time(),
        audit=str(archive),repair='Rechecked exited process state; restored only proven zero-start attempts.')
    write(root/'r2-handover.json',state)
    # Remove only the repair driver's specific temporary hold after activation.
    hold=root/'R2-ZERO-START-HOLD.json';assert read(hold)['owner']==1216928;hold.unlink()
    print(json.dumps(state),flush=True)
    code=child.wait();state.update(status='r2_exited',exit_code=code,at=time.time());write(root/'r2-handover.json',state)


if __name__=='__main__':main()
