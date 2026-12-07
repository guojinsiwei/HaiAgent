import json
import os
from pathlib import Path
import subprocess
import sys
import tarfile


def main(root,host):
    root=Path(root).resolve()
    assert not (root/'runtime-r2').exists()
    with tarfile.open(root/'runtime-r2.tar.gz') as tar:
        for member in tar.getmembers():
            destination=(root/member.name).resolve()
            assert member.isfile() and destination.is_relative_to(root/'runtime-r2')
            destination.parent.mkdir(parents=True,exist_ok=True)
            with tar.extractfile(member) as src,destination.open('xb') as dst:dst.write(src.read())
    settings=json.loads((root/'settings.json').read_text())
    settings['pythonpath']=[s.replace(str(root/'runtime'),str(root/'runtime-r2')) for s in settings['pythonpath']]
    sys.path[:0]=settings['pythonpath']
    from additive.prepare import prepare,verify_prepared
    old=json.loads((root/'prepared/plan.json').read_text())
    config=json.loads((root/'prepared/full.json').read_text())
    new=prepare(root/'prepared-r2',old['model'],tasks=old['tasks'],limits=config['limits'],design=old['design'])
    assert new['source_sha256']=='1a02f242e0ef2d6c35d412d59c676ae1bd2ee30eea56220970153ad5504a5273'
    verify_prepared(root/'prepared-r2')
    assert json.loads((root/'prepared-r2/full.json').read_text())==config
    (root/'settings-r2.json').write_text(json.dumps(settings,indent=2))
    source=(root/'launch_zh.py').read_text()
    assert 'R2-ZERO-START-HOLD' not in source
    replacement=source.replace("root/'settings.json'","root/'settings-r2.json'").replace("root/'prepared'","root/'prepared-r2'").replace("directory/'zh-v1'","directory/'zh-r2'")
    compile(replacement,'launch_zh_r2.py','exec');(root/'launch_zh_r2.py').write_text(replacement)
    (root/'launch_zh.before-r2.py').write_text(source)
    guard='''    root=args.root.resolve()
    if args.mode=='episode':
        while (root/'R2-ZERO-START-HOLD.json').exists():
            if (root/'USER-STOP.json').exists():raise RuntimeError('user_stop')
            value=dict(pid=os.getpid(),at=now(),waiting=True,model_requests=0,agent_gui_actions=0,reason='ZH r2 pre-model pre-GUI boundary')
            write(args.job.parent/'r2-zero-start.json',value)
            write(args.job.parent/'admission-wait.json',value)
            time.sleep(1)
'''
    assert source.count('def main(args):\n')==1
    guarded=source.replace('def main(args):\n','def main(args):\n'+guard)
    compile(guarded,'launch_zh.py','exec')
    temp=root/'launch_zh.guard.tmp';temp.write_text(guarded);temp.replace(root/'launch_zh.py')
    env=dict(os.environ)
    if host=='school':
        python='/data/share/lizh639/jz-live-validation-20261104/cua-lite-integration-20261107/env/bin/python'
        command=[python,'/data/share/lizh639/cm-live-validation-20261103/run_with_credential.py',python,'-u',str(root/'handover_r2.py'),'--root',str(root)]
    else:
        env.update(json.loads(Path('/mnt/lizh639/jz-webarena-lite-20261107/environment.json').read_text()))
        command=['/mnt/lizh639/gui-web-formal-20261101/venv311/bin/python','-u',str(root/'handover_r2.py'),'--root',str(root)]
    env['PYTHONPATH']=os.pathsep.join(settings['pythonpath'])
    with (root/'handover-r2.log').open('xb') as log:
        child=subprocess.Popen(command,env=env,stdin=subprocess.DEVNULL,stdout=log,stderr=log,start_new_session=True)
    receipt=dict(status='r2_frozen_safe_handover_started',pid=child.pid,source_sha256=new['source_sha256'],
                 original_source_preserved=True,first_wave_finishes_naturally=True)
    (root/'r2-deployment.json').write_text(json.dumps(receipt,indent=2))
    print(json.dumps(receipt))


if __name__=='__main__':main(sys.argv[1],sys.argv[2])
