"""Replace an unmutated waiting supervisor; never stop a task coordinator."""
from pathlib import Path
import argparse
import json
import os
import signal
import subprocess
import time

def read(p):return json.loads(p.read_text())
def ps(pid):
    try:return Path('/proc/%s/stat'%pid).read_text().split(') ',1)[1].split()[0]
    except FileNotFoundError:return None

def main(root,name,arms):
    root=Path(root);stage=root/'maintenance/engineering-replay-v1';state_path=stage/('migration-'+name+'.json')
    state=read(state_path);old=state['pid']
    if any(v['phase']!='waiting_safe_boundary' for v in state['arms'].values()):
        print('already progressing; no supervisor restart',name);return
    cmd=Path('/proc/%s/cmdline'%old).read_bytes().replace(b'\0',b' ')
    assert b'migrate_engineering.py' in cmd and str(root).encode() in cmd
    os.kill(old,signal.SIGSTOP)
    for _ in range(100):
        if ps(old)=='T':break
        time.sleep(.1)
    else:
        os.kill(old,signal.SIGCONT);print('supervisor in storage wait; left intact',name);return
    state=read(state_path)
    safe=(not (stage/'invalidated').exists() and all(v['phase']=='waiting_safe_boundary' and ps(v['old_pid'])!='T' for v in state['arms'].values()))
    if not safe:
        os.kill(old,signal.SIGCONT);print('transition underway; left intact',name);return
    os.kill(old,signal.SIGTERM);os.kill(old,signal.SIGCONT)
    for _ in range(100):
        if ps(old) in (None,'Z','X'):break
        time.sleep(.1)
    else:raise RuntimeError('waiting supervisor did not exit; no duplicate launched')
    env=dict(os.environ,CUDA_VISIBLE_DEVICES='',NVIDIA_VISIBLE_DEVICES='void')
    if str(root).startswith('/data/'):
        python='/data/share/lizh639/jz-live-validation-20261104/cua-lite-integration-20261107/env/bin/python'
        source='/data/share/lizh639/jz-live-validation-20261104/webarena-lite-solver-glm-20261107/migrate_engineering.py'
        command=[python,'/data/share/lizh639/cm-live-validation-20261103/run_with_credential.py',python,'-u',source]
    else:
        env.update(read(Path('/mnt/lizh639/jz-webarena-lite-20261107/environment.json')))
        command=['/mnt/lizh639/gui-web-formal-20261101/venv311/bin/python','-u','/mnt/lizh639/jz-webarena-lite-20261107/solver-seed/maintenance/engineering-code/migrate_engineering.py']
    command+=['--root',str(root),'--name',name,'--arms',*arms,'--resume-waiting']
    with (stage/('supervisor-'+name+'-io-fixed.log')).open('xb') as log:
        child=subprocess.Popen(command,env=env,stdin=subprocess.DEVNULL,stdout=log,stderr=log,start_new_session=True)
    receipt={'old_pid':old,'new_pid':child.pid,'at':time.time(),'coordinators_untouched':True,'name':name}
    (stage/('supervisor-'+name+'-io-fixed.json')).write_text(json.dumps(receipt,indent=2));print(json.dumps(receipt))

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('root');p.add_argument('name');p.add_argument('arms',nargs='+');a=p.parse_args();main(a.root,a.name,a.arms)
