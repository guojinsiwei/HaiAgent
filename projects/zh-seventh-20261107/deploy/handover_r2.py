"""Drain the first ZH wave and adopt its scored G0 evidence with frozen r2.

Only the ZH coordinator is paused. Future zero-start children wait at an
external guard; all already-started children finish normally. No task replay.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import signal
import subprocess
import sys
import time


def read(p):return json.loads(p.read_text())
def write(p,v):
    q=p.with_name(p.name+'.tmp');q.write_text(json.dumps(v,indent=2));q.replace(p)
def alive(pid):
    try:return Path('/proc/%s/stat'%pid).read_text().split(') ',1)[1].split()[0]!='Z'
    except FileNotFoundError:return False
def workers(root,coordinator):
    result=[]
    for p in (root/'arms/full/train').glob('task-*/worker.json'):
        value=read(p);pid=value['pid']
        if value.get('coordinator_pid')!=coordinator or not alive(pid):continue
        # SIGTERM can empty cmdline a few scheduling ticks before stat turns Z.
        # Recheck the actual process state before treating that race as reuse.
        cmd=[]
        for _ in range(20):
            try:raw=Path('/proc/%s/cmdline'%pid).read_bytes()
            except FileNotFoundError:raw=b''
            if raw:
                cmd=raw.split(b'\0');break
            if not alive(pid):break
            time.sleep(.05)
        if not cmd and not alive(pid):continue
        if str(root).encode() not in cmd or str(p.parent/'execution.json').encode() not in cmd:
            raise RuntimeError('worker PID identity changed')
        guard=p.parent/'r2-zero-start.json'
        parked=guard.exists() and read(guard).get('pid')==pid and read(guard).get('model_requests')==0
        result.append(dict(pid=pid,case=str(p.parent),parked_zero_start=parked))
    return result


def main(root):
    root=root.resolve();shared=Path(read(root/'settings.json')['shared_root'])
    assert root==shared/'maintenance/zh'
    launch=read(root/'launch.json');old=launch['workers']['full']
    state_path=root/'r2-handover.json';hold=root/'R2-ZERO-START-HOLD.json'
    if state_path.exists():raise RuntimeError('handover already recorded; inspect before restart')
    assert alive(old)
    cmd=Path('/proc/%s/cmdline'%old).read_bytes().split(b'\0')
    assert str(root).encode() in cmd and b'arm' in cmd
    state=dict(pid=os.getpid(),at=time.time(),status='waiting_first_wave_boundary',old_coordinator=old)
    write(state_path,state);write(hold,dict(owner=os.getpid(),reason='ZH r2 safe boundary'))
    stopped=False
    try:
        deadline=time.monotonic()+7200
        while True:
            if any((r/'USER-STOP.json').exists() for r in (root,shared)):
                raise RuntimeError('user_stop')
            active=workers(root,old)
            if len(active)>=2 and all(x['parked_zero_start'] for x in active):
                status=read(root/'arms/full/train/status.json')
                if not 1<=len(status['results'])<8:
                    raise RuntimeError('unexpected checkpoint progress; requires manual review')
                os.kill(old,signal.SIGSTOP);stopped=True
                active=workers(root,old)
                assert all(x['parked_zero_start'] for x in active)
                break
            if not alive(old):raise RuntimeError('old coordinator exited before safe boundary')
            if time.monotonic()>deadline:raise TimeoutError('safe boundary wait exceeded 7200s')
            time.sleep(2)
        state.update(status='adopting_completed_first_wave',at=time.time(),parked=active)
        write(state_path,state)
        for item in active:os.kill(item['pid'],signal.SIGTERM)
        for _ in range(100):
            if not workers(root,old):break
            time.sleep(.1)
        if workers(root,old):raise RuntimeError('zero-start processes have not exited')
        os.kill(old,signal.SIGTERM);os.kill(old,signal.SIGCONT);stopped=False
        for _ in range(100):
            if not alive(old):break
            time.sleep(.1)
        if alive(old):raise RuntimeError('drained coordinator has not exited')
        # No paid work occurred in these future attempts: the guard runs before
        # model/session creation or environment import/setup.
        archive=root/'r2-zero-start-archive';archive.mkdir()
        for item in active:
            case=Path(item['case']);assert case.is_relative_to(root)
            assert not (case/'model').exists() and not (case/'episode').exists()
            case.rename(archive/case.name)
        status_path=root/'arms/full/train/status.json';status=read(status_path)
        old_status_bytes=status_path.read_bytes()
        (root/'r2-status-before-adoption.json').write_bytes(old_status_bytes)
        for row in status['results']:
            row['runtime_source']=launch['source_sha256']
        write(status_path,status)
        assert not read(root/'arms/full/train/registry/registry.json')['candidates']
        with (root/'full-r2.log').open('xb') as log:
            child=subprocess.Popen([sys.executable,'-u',str(root/'launch_zh_r2.py'),
                 'arm','--root',str(root),'--arm','full','--resume'],stdin=subprocess.DEVNULL,
                 stdout=log,stderr=log,start_new_session=True)
        time.sleep(1)
        if child.poll() is not None:raise RuntimeError('r2 coordinator exited; inspect full-r2.log')
        frozen=read(root/'prepared-r2/plan.json')
        launch.update(pid=os.getpid(),previous_manager_pid=launch['pid'],source_sha256=frozen['source_sha256'],
                      workers={'full':child.pid},settings=read(root/'settings-r2.json'),
                      active_entry=str(root/'launch_zh_r2.py'),handover=str(state_path))
        write(root/'launch.json',launch)
        state.update(status='r2_running',new_coordinator=child.pid,retained=len(status['results']),
                     source_sha256=frozen['source_sha256'],first_wave_source=read(root/'prepared/plan.json')['source_sha256'],
                     preserved_status_sha256=hashlib.sha256(old_status_bytes).hexdigest(),at=time.time())
        write(state_path,state)
        hold.unlink()
        code=child.wait();state.update(status='r2_exited',exit_code=code,at=time.time());write(state_path,state)
    except BaseException as exc:
        state.update(status='handover_requires_review',error=type(exc).__name__+': '+str(exc),at=time.time())
        write(state_path,state)
        if stopped and alive(old):os.kill(old,signal.SIGCONT)
        # Keep future-start hold on failure until reviewed; paid children were
        # never killed and other six groups have no connection to this hold.
        raise


if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--root',type=Path,required=True)
    main(p.parse_args().root)
