"""Explicitly authorized ZH-only invalidation and fresh deployment.

The previous root becomes an archive. Stop new old-version work; let existing
episodes finish and close their own environments. No grades or ledger rows move.
"""
import json
import os
from pathlib import Path
import signal
import subprocess
import sys
import time


def read(p):return json.loads(p.read_text())
def write(p,v):
    t=p.with_name(p.name+'.tmp');t.write_text(json.dumps(v,ensure_ascii=True,indent=2));t.replace(p)
def proc(pid):
    try:
        p=Path('/proc')/str(pid)
        stat=(p/'stat').read_text().split(') ',1)[1].split()
        return dict(pid=pid,state=stat[0],start=stat[19],argv=(p/'cmdline').read_bytes().split(b'\0')[:-1])
    except FileNotFoundError:return None
def belongs(p,root):
    if not p or p['state'] in ('Z','X'):return False
    args=[s.decode(errors='replace') for s in p['argv']]
    return '--root' in args and args[args.index('--root')+1]==str(root)
def signal_exact(p,sig):
    actual=proc(p['pid'])
    if actual and actual['start']==p['start'] and actual['state'] not in ('Z','X'):
        os.kill(p['pid'],sig)
def owned(root):
    return [p for f in Path('/proc').iterdir() if f.name.isdecimal()
            for p in [proc(int(f.name))] if belongs(p,root)]
def public(p):return {k:v for k,v in p.items() if k!='argv'}


def drain(root):
    old=root.parent/'zh';receipt=read(root/'replacement.json')
    controls=receipt['old_controls']
    while True:
        remaining=[p for p in owned(old) if b'episode' in p['argv']]
        # Parked failed attempts have already returned. Terminate their wait only.
        for p in remaining:
            args=[a.decode(errors='replace') for a in p['argv']]
            if '--job' not in args:continue
            case=Path(args[args.index('--job')+1]).parent
            marker=case/'admission-wait.json'
            if marker.exists():
                m=read(marker)
                if m.get('waiting') and 'engineering repair pending' in m.get('reason',''):
                    signal_exact(p,signal.SIGTERM)
        if not remaining:break
        write(root/'old-drain.json',dict(status='draining_invalidated_episodes',at=time.time(),
                                       pids=[public(p) for p in remaining]))
        time.sleep(5)
    write(old/'USER-STOP.json',dict(reason='user invalidated all old ZH results; replaced by ZH v3',
                                  replacement=str(root),at=time.time()))
    for p in controls:
        signal_exact(p,signal.SIGTERM)
        signal_exact(p,signal.SIGCONT)
    time.sleep(1)
    write(root/'old-drain.json',dict(status='old_episodes_finished',at=time.time(),
                                   old_processes=[public(p) for p in owned(old)]))


def start(root,host):
    root=Path(root).resolve();old=root.parent/'zh';shared=root.parent.parent
    assert root.name=='zh-v3' and read(root/'preflight.json')['status']=='prepared_not_started'
    assert not (root/'launch.json').exists() and not (root/'replacement.json').exists()
    assert not (root/'arms').exists()
    for scope in (shared,root):
        assert not any((scope/m).exists() for m in ('USER-STOP.json','MAINTENANCE-HOLD.json'))
    processes=owned(old)
    controls=[p for p in processes if any(x in p['argv'] for x in (b'arm',b'manager'))]
    episodes=[p for p in processes if b'episode' in p['argv']]
    assert all(p in controls or p in episodes for p in processes),'unclassified old ZH process'
    for p in controls:signal_exact(p,signal.SIGSTOP)
    receipt=dict(status='old_invalidated_new_starting',at=time.time(),old_root=str(old),new_root=str(root),
                 old_controls=[public(p) for p in controls],old_episodes=[public(p) for p in episodes],
                 invalidated='ALL old ZH grades, trajectories, experiences, candidates and versions',
                 archival_policy='old root retained in full; never import into new statistics or registry',
                 old_six_unchanged=True,ledger_unchanged=True)
    write(root/'replacement.json',receipt);write(old/'SUPERSEDED.json',receipt)
    env=dict(os.environ,PYTHONUNBUFFERED='1',CUDA_VISIBLE_DEVICES='',NVIDIA_VISIBLE_DEVICES='void')
    if host=='school':
        python='/data/share/lizh639/jz-live-validation-20261104/cua-lite-integration-20261107/env/bin/python'
        prefix=[python,'/data/share/lizh639/cm-live-validation-20261103/run_with_credential.py',python]
    else:
        assert host=='cube2'
        env.update(read(Path('/mnt/lizh639/jz-webarena-lite-20261107/environment.json')))
        python='/mnt/lizh639/gui-web-formal-20261101/venv311/bin/python';prefix=[python]
    env['PYTHONPATH']=os.pathsep.join(read(root/'settings.json')['pythonpath'])
    with (root/'old-drain.log').open('xb') as log:
        drainer=subprocess.Popen([python,str(root/'switch.py'),'drain',str(root)],cwd=root,
            stdin=subprocess.DEVNULL,stdout=log,stderr=log,start_new_session=True,env=env)
    with (root/'manager.log').open('xb') as log:
        manager=subprocess.Popen(prefix+['-u',str(root/'launch_zh.py'),'manager','--root',str(root)],cwd=root,
            stdin=subprocess.DEVNULL,stdout=log,stderr=log,start_new_session=True,env=env)
    write(root/'start-receipt.json',dict(pid=manager.pid,drainer_pid=drainer.pid,at=time.time(),host=host))
    print(json.dumps(dict(manager_pid=manager.pid,drainer_pid=drainer.pid,root=str(root))))


if __name__=='__main__':
    if sys.argv[1]=='drain':drain(Path(sys.argv[2]))
    else:start(Path(sys.argv[2]),sys.argv[3])
