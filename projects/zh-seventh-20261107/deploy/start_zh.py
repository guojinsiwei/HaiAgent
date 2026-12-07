"""Start only the new, preflighted ZH group; never restore an existing run."""
import argparse
import json
import os
from pathlib import Path
import subprocess
import time


def main(root, host):
    root=root.resolve()
    settings=json.loads((root/'settings.json').read_text())
    shared=Path(settings['shared_root'])
    assert root==shared/'maintenance/zh'
    assert not (root/'launch.json').exists()
    assert not (root/'arms').exists()
    assert json.loads((root/'preflight.json').read_text())['status']=='prepared_not_started'
    for scope in (root,shared):
        assert not any((scope/name).exists() for name in ['USER-STOP.json','MAINTENANCE-HOLD.json'])
    env=dict(os.environ, PYTHONUNBUFFERED='1', CUDA_VISIBLE_DEVICES='', NVIDIA_VISIBLE_DEVICES='void')
    if host=='school':
        python='/data/share/lizh639/jz-live-validation-20261104/cua-lite-integration-20261107/env/bin/python'
        credential='/data/share/lizh639/cm-live-validation-20261103/run_with_credential.py'
        cmd=[python,credential,python,'-u',str(root/'launch_zh.py'),'manager','--root',str(root)]
    else:
        assert host=='cube2'
        environment=json.loads(Path('/mnt/lizh639/jz-webarena-lite-20261107/environment.json').read_text())
        env.update(environment)
        python='/mnt/lizh639/gui-web-formal-20261101/venv311/bin/python'
        cmd=[python,'-u',str(root/'launch_zh.py'),'manager','--root',str(root)]
    env['PYTHONPATH']=os.pathsep.join(settings['pythonpath'])
    with (root/'manager.log').open('xb') as log:
        process=subprocess.Popen(cmd,stdin=subprocess.DEVNULL,stdout=log,stderr=log,
             cwd=root,env=env,start_new_session=True)
    time.sleep(1)
    if process.poll() is not None:
        raise RuntimeError('ZH manager exited; inspect manager.log before any retry')
    receipt=dict(host=host,pid=process.pid,root=str(root),at=time.time(),
                 status='manager_spawned_verify_real_episode',existing_six_untouched=True)
    (root/'start-receipt.json').write_text(json.dumps(receipt,indent=2))
    print(json.dumps(receipt))


if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--root',type=Path,required=True)
    p.add_argument('--host',choices=['school','cube2'],required=True)
    a=p.parse_args();main(a.root,a.host)
