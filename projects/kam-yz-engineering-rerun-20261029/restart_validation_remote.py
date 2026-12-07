from pathlib import Path
import json,os,signal,subprocess,time
import psutil
N=Path('/data/share/lizh639/kam-yz-login-repair-20261030')
target=str(N/'validate_remote_login.py');stopped=[]
for p in psutil.process_iter(['pid','cmdline','uids']):
    cmd=p.info['cmdline'] or []
    if target not in cmd:continue
    assert p.info['uids'].real==os.getuid()
    children=p.children(recursive=True)
    tests=[c for c in children if '-m' in c.cmdline() and 'unittest' in c.cmdline()]
    assert len(tests)==1,'Only an owned unittest validation may be interrupted'
    # Every descendant belongs to this isolated offline unittest process.
    # Terminate the validator first so it cannot launch a subsequent phase.
    owned=[c for c in children if c.uids().real==os.getuid()]
    assert len(owned)==len(children)
    p.terminate()
    for c in reversed(owned):
        try:c.terminate()
        except psutil.NoSuchProcess:pass
    _,alive=psutil.wait_procs(owned+[p],timeout=8)
    for c in alive:
        try:
            if c.status()!=psutil.STATUS_ZOMBIE:c.kill()
        except psutil.NoSuchProcess:pass
    time.sleep(1)
    assert not p.is_running() or p.status()==psutil.STATUS_ZOMBIE,'Old validator still running'
    stopped.append(p.pid)
stamp=str(time.time_ns())
for name in ['validation-launch.log','regression-node.log','regression-python.log']:
    p=N/'preflight-logs'/name
    if p.exists():p.rename(p.with_name(stamp+'-before-ram-'+name))
with (N/'preflight-logs/validation-launch.log').open('w') as log:
    proc=subprocess.Popen(['python3',target],cwd=N,stdin=subprocess.DEVNULL,stdout=log,stderr=log,start_new_session=True)
print(json.dumps({'stopped_validation_pids':stopped,'validation_pid':proc.pid,'test_temporary':'/dev/shm/kam-login-validation-lizh639-20261030'}))
