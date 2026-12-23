"""Copy only immutable runtime inputs; leave the live wave, runs and keys in place."""
from pathlib import Path
import os,shutil,tempfile,fcntl
import five, train
from engine import ROOT,read,save,check,digest
from five import sha

BASE=Path('/mnt/data3/surf3/delta-five-20261217')
OLD=BASE/'core'
NEW=BASE/'extension'
PIN='05c53a85dbec81c85288bd8ca72d8b3fba0bcea14ba1f58429b446e23e23d3f3'
PLAN={
    'appworld':'5277e5c627518f07f03b2095ff216fd7967464ecbf7051fb8def03676e7e03a1',
    'tb21':'c3ddbfa56ee8a934bc1209d067ab4a52c39ec931ba2c2360f1d675af8154a5ba',
    'longcli':'27e552559ef8c5e130e832c04c1d54dea4ba7c0d826ea0f468a40670cefe465b',
    'sweverified':'dad4500c39201e96c4116b8db729676cd0a96b4d8af0ca576e9a0a16a7235906',
    'swepro':'2eb055c5578dc27eefec20f0d209b8bf6d59589f1c51df7604e5a65dddbb6d01'}
BUNDLES={'semantic':'semantic12','r12':'bundle12'}
BUNDLE_ROOT=BASE.parent/'delta-evo-r12-20261217'

def integrity():
    cfg=read('campaign.json')
    check(ROOT==Path.cwd() and ROOT in (OLD,NEW) and digest(cfg)==PIN and
          cfg['binding']==five.B and cfg['source']==five.ex.signature(),'runtime drift')
    check(all(sha(ROOT/'ops'/k)==v for k,v in cfg['ops'].items()),'ops drift')
    for b,pin in PLAN.items():
        p=read('plans/'+b+'.json')
        check(p['pin']==pin==digest([p['cfg'],p['jobs']]) and p['cfg']['binding']==five.B,'plan drift')

def stage():
    os.umask(0o077)
    check(ROOT==OLD and not os.path.lexists(NEW),'existing bridge')
    five.gate.MODEL=five.MODEL
    integrity()
    paths={ROOT/k for k in train.inputs()['hashes']}
    for pat in ('native/*.mjs','finish/*.mjs','finish/*.py','ops/*.py','ops/*.mjs',
                'gym_ready.json','gym_manifest.json','delta2_evo/datasets/*-index.json',
                'delta2_evo/package.json','delta2_evo/datasets/pilot.json','delta2_evo/profiles/v2.json',
                'evolved11.json','binding.json','campaign.json','plans/*.json','plans/*.ready','plans/*.accepted'):
        paths.update(ROOT.glob(pat))
    with tempfile.TemporaryDirectory(dir=BASE,prefix='.frozen-') as name:
        tmp=Path(name)
        for path in paths:
            check(path.resolve()==path and path.is_file(),'untrusted input')
            dst=tmp/path.relative_to(ROOT)
            dst.parent.mkdir(parents=True,exist_ok=True)
            shutil.copyfile(path,dst)
        for n in ('assets','projects','venv'):
            x=(ROOT/n).resolve(strict=True)
            check(x==BASE.parent/'delta2-evo-pilot-20261214'/n,'asset drift')
            (tmp/n).symlink_to(x)
        for n in ('logs','runs'):(tmp/n).mkdir()
        save(tmp/'bridge.json',dict(source=PIN,files={str(p.relative_to(ROOT)):sha(p) for p in sorted(paths)}))
        tmp.rename(NEW)
    print('Frozen inputs',len(paths))

def initialize():
    import r12arm,handover
    check(ROOT==NEW==Path.cwd() and not five.ex.blocked(),'unexpected bridge or stop')
    five.gate.MODEL=five.MODEL
    integrity()
    # The original initializer pins a single directory. Validate the fresh root
    # explicitly, run the exact same overlays and validate both worker hashes.
    check(five.MODEL==five.B['model']==five.relay10.MODEL and
          five.engine.WORKER==five.B['worker'] and five.digest(five.R11)==five.B['evolution'] and
          five.ex.fingerprint(five.ARMS['r11'])==five.R11['behavior'],'arm drift')
    five.setup()
    five.transport_g2.install()
    prev=five.engine.prepare_files
    def prepare(job,tmp):
        result=prev(job,tmp)
        five.transport11.adapt(tmp)
        return result
    five.engine.prepare_files=prepare
    five.host.evaluate=five.evaluate
    five.module=handover.modules
    info={n:r12arm.install(BUNDLE_ROOT/b) for n,b in BUNDLES.items()}
    return info

if __name__=='__main__':
    if ROOT==OLD:
        with open(BASE/'repair/stage.lock','a') as f:
            fcntl.flock(f,fcntl.LOCK_EX|fcntl.LOCK_NB)
            stage()
    else:
        import r12arm
        info=initialize()
        row=read('plans/tb21.json')['jobs'][0]['row']
        for n,v in info.items():print(n,r12arm.preflight(v,row))
        print('ROUTE',five.route())
