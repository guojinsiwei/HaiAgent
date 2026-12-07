"""Prepare a frozen launcher and an early, per-arm zero-start handover guard."""
import hashlib
import json
from pathlib import Path
import shutil
import sys


def main(root, name):
    stage=root/'maintenance/protocol-v3'
    settings=json.loads((root/'settings.json').read_text())
    paths=settings['pythonpath']
    old_runtime=root/('runtime' if name=='school' else 'jz-runtime')
    settings['pythonpath']=[str(stage/'runtime') if p==str(old_runtime) else
                           str(stage/'runtime/yz_source') if p==str(old_runtime/'yz_source') else p
                           for p in paths]
    (stage/'settings.json').write_text(json.dumps(settings,indent=2))
    original=root/('launch-low2.py' if name=='school' else 'launch.py')
    source=original.read_text()
    if 'protocol-migration pre-model hold' in source:
        source=(stage/'launcher.before-guard.py').read_text()
    else:
        (stage/'launcher.before-guard.py').write_text(source)
    canonical=stage/'canonical-launcher.py'
    base=canonical.read_text() if canonical.exists() else source
    new=base.replace("settings=read(root/'settings.json')", "settings=read(root/'maintenance/protocol-v3/settings.json')")
    if name!='school':
        # WebArena does not import the school-only desktop admission module.
        new=new.replace('        from admission import episode_slot\n',
                        "        if settings['benchmark']=='cua_lite_osworld':\n            from admission import episode_slot\n")
    new=new.replace("verify_prepared(root/'prepared')", "verify_prepared(root/'maintenance/protocol-v3/prepared')")
    new=new.replace("read(root/'prepared'/(args.arm+'.json'))", "read(root/'maintenance/protocol-v3/prepared'/(args.arm+'.json'))")
    needle='    def clients(directory,purpose):\n'
    assert new.count(needle)==1
    new=new.replace(needle,needle+"        directory=directory/'protocol-v3'  # new billing/session scope; old calls never replayed\n",1)
    new=new.replace("armroot/'evaluation'),", "armroot/'evaluation-protocol-v3'),")
    needle="        concurrency=settings['per_arm_concurrency'],episode_runner=isolated,resume=args.resume)"
    assert new.count(needle)==1
    new=new.replace(needle,"        concurrency=settings['per_arm_concurrency'],episode_runner=isolated,resume=args.resume,\n"
                     "        replay_manifest=None if args.resume else read(armroot/'protocol-v3-reconciliation.json')['train'])")
    needle="            concurrency=settings['per_arm_concurrency'],episode_runner=isolated)"
    assert new.count(needle)==1
    new=new.replace(needle,"            concurrency=settings['per_arm_concurrency'],episode_runner=isolated,\n"
                     "            replay_manifest=read(armroot/'protocol-v3-reconciliation.json')['heldout'])")
    compile(new,'launch-protocol-v3.py','exec')
    path=root/'launch-protocol-v3.py'
    if path.exists() and path.read_text()!=new:
        raise ValueError('different protocol launcher already exists')
    path.write_text(new)
    # Only future old-runtime episode subprocesses wait. Other arms and already
    # executing episodes see no stop marker or changed Agent source.
    needle="    root=args.root.resolve();settings=read(root/'settings.json')"
    assert source.count(needle)==1
    guard="""    root=args.root.resolve()
    if args.mode=='episode':
        hold=root/'maintenance/protocol-v3/holds'/(args.arm+'.json')
        while hold.exists():
            if (root/'USER-STOP.json').exists():raise RuntimeError('user_stop')
            write(args.job.parent/'admission-wait.json',dict(pid=os.getpid(),at=now(),waiting=True,
                model_requests=0,agent_gui_actions=0,reason='protocol-migration pre-model hold'))
            time.sleep(2)
    settings=read(root/'settings.json')"""
    guarded=source.replace(needle,guard)
    compile(guarded,str(original),'exec')
    temp=original.with_suffix('.guard.tmp')
    temp.write_text(guarded)
    temp.replace(original)
    receipt={'name':name,'new_entry':str(path),'new_entry_sha256':hashlib.sha256(new.encode()).hexdigest(),
             'guarded_old_entry':str(original),'source_sha256':json.loads((stage/'prepared/plan.json').read_text())['source_sha256'],
             'scope':'per-arm holds only; no hold created by preparation; in-flight Agent code untouched'}
    (stage/('host-preparation-'+name+'.json')).write_text(json.dumps(receipt,indent=2))
    print(json.dumps(receipt),flush=True)


if __name__=='__main__':
    main(Path(sys.argv[1]).resolve(),sys.argv[2])
