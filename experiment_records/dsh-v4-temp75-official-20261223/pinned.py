"""Same SWE fork inputs. Independent temperature arms, no inherited results."""
from pathlib import Path
import fcntl, os, subprocess
import official1214 as k
import strict_points
from wire import ROOT, now, read, serial, save, sha
from roll_seal import require
from settings75 import CFG, TEMPS, ARMS, REPEATS, CAP, RATES

B=Path(__file__).resolve().parent
OLD=ROOT/'rollout-single-1214-20261222'
EAD=ROOT.parent/'ead-v4-dsh-deepseek-25-20261220'
V4='d5ce0fbb36ecb30ca80ad7aeb4898f49b24fa48ef5f8e7b8ddc647594f1a0fea'
SOURCE='43fca202ef3769dc0599df53f458eeeaaf10c007e468dc52b3eb8d247b6780be'
LAST=ROOT/'dsh-v4-full-1214-20261223'
LAST_ID='d8cf0c16df5dcf7723a665d341ad3adaf4ec1ea739ad1f31723bb09ea9eeae08'
PREV=ROOT/'dsh-v4-fork-1214-20261223'
PREV_ID='0ca8e4ef7f0b3bd69267b383d9b93ad3604d6b5808e86d013e6b5aa7e0b5d5c5'

def locks():
    os.umask(0o077)
    held=[]
    for r in (B,LAST,PREV,OLD,k.B,k.BASE,k.original.OLD,k.original.formal.PILOT):
        f=(r/'campaign.lock').open('a')
        fcntl.flock(f,fcntl.LOCK_EX | fcntl.LOCK_NB)
        held.append(f)
    return held

def require_mini_off():
    last=read(LAST/'state.json')
    require(last['plan']==read(LAST/'USER-STOP')['plan']==LAST_ID and last['phase']=='paused'
            and not last['active'] and read(LAST/'turns200/policy.json')['turns']==200, 'previous run changed')
    prior=read(PREV/'state.json')
    require(prior['plan']==read(PREV/'USER-STOP')['plan']==PREV_ID and not prior['active']
            and prior['phase']=='paused','old DSH not drained')
    st=read(OLD/'state.json')
    require(st['plan']==read(OLD/'USER-STOP')['plan']==SOURCE and not st['active'] and
            st['phase']=='paused' and not Path('/proc',str(st['pid'])).exists(),'mini not stopped')
    require(not any((r/s).exists() for r in (ROOT,B) for s in ('STOP','USER-STOP','PAID_START_HOLD','DRAIN')),'stopped')

def prepare():
    require_mini_off()
    old=read(OLD/'design.json')
    require(old.pop('id')==SOURCE==sha(serial(old)) and old['cfg']==k.CFG,'wrong mini release')
    require(all(sha((ROOT/f).read_bytes())==h for f,h in old['sources'].items()),'archival code changed')
    p=read(EAD/'campaign.json')['plan']
    require(p['dsh']=='0.2.0-rc.2' and p['v4']==V4 and len(p['source'])==45,'wrong dsh')
    runtime=Path(p['assets'])
    files={f.name:sha(f.read_bytes()) for f in (runtime/'native').glob('*.mjs')}
    require(files==p['source'] and sha(serial(files))==V4,'v4 release drift')
    require(sha((runtime/'assets/kz/node_modules/@deepseek-ai/dsh/package.json').read_bytes())==
             '0a85203e3e907dd2e3bec34324a2494758ca6cdee234b07090a7c8df0b11acac','DSH drift')
    require(B.name=='dsh-v4-temp75-official-20261223' and CAP==75 and REPEATS==6,'wrong deployment')
    origin=read(LAST/'design.json')
    require(origin.pop('id')==LAST_ID==sha(serial(origin)) and origin['points']==old['points'],'different forks')
    pts=origin['points'][:4]
    require([x['task'] for x in pts]==['pytest-dev__pytest-7324','pydata__xarray-4687',
            'pylint-dev__pylint-7080','pydata__xarray-6599'],'fork order changed')
    for pt in pts:
        d=OLD/'points'/pt['id']
        require(pt['origin']['score']==pt['pre_score']==0 and pt['origin']['turns']>pt['cut']+1,'not a failed fork')
        strict_points.validate(pt)
        for name,key in [('base.diff','patch'),('tmp.tar','tmp'),('prefix.json','prefix_hash')]:
            require(sha((d/name).read_bytes())==pt[key],'seed changed')
        require(read(d/'prior.json')['score']==0,'breakpoint already solved')
        for image in (pt['image'],pt['base_image']):
            check=subprocess.check_output(['docker','image','inspect','--format','{{.Id}}',image],text=True).strip()
            require(check==image,'wrong image')
    # Rotate launch order within each quartet so no one arm always runs first.
    jobs=[]
    for n in range(REPEATS):
        for j,pt in enumerate(pts):
            shift=(n+j)%4
            jobs.extend([pt['id'],n,a] for a in ARMS[shift:]+ARMS[:shift])
    require(len(jobs)==len(set(map(tuple,jobs)))==96,'bad roster')
    require((old['workers'],old['api_slots'],old['seconds'],old['max_tokens'],old['samples'])==(8,4,7200,16384,1),'drift')
    design={k:old[k] for k in ('max_tokens','api_slots','workers','seconds','samples')}
    design.update(experiment=B.name,seed_plan=SOURCE,points=pts,arms=list(ARMS),jobs=jobs,
        repeats=REPEATS,cfg=CFG,temperature=TEMPS,auxiliary_temperature=.3,price_cny=list(RATES),
        dsh=p['dsh'],v4=V4,maxRequests=400,maxTools=600,turns=CAP,cap=None,batch_ceiling_cny=None,
        inherited=[],method='Original Delta v4. Matched restored snapshots, fresh sessions, independent draws.',
        sources={str(f.relative_to(ROOT)):sha(f.read_bytes()) for f in [ROOT/'wire.py',ROOT/'route.py',ROOT/'roll_seal.py',ROOT/'roll_run.py',
           ROOT/'env_swe.py',ROOT/'evaluator/official.py',ROOT/'data/tasks.json',B/'route.yml',*B.glob('*.mjs'),*B.glob('*.py')]},
        external={str(f):sha(f.read_bytes()) for f in (EAD/'deep.py',EAD/'route.yml',EAD/'support/review-client.mjs')})
    design['id']=sha(serial(design))
    if (B/'design.json').exists():require(design==read(B/'design.json'),'sealed deployment changed')
    return design,{}

if __name__=='__main__':
    handles=locks()
    p,_=prepare()
    print(now(),p['dsh'],p['v4'],len(p['jobs']),p['batch_ceiling_cny'],[x['task'] for x in p['points']])
