"""150 fresh DSH trajectories, matched initial observations, no prior scores."""
from pathlib import Path
import fcntl, os, subprocess
import official1214 as k
import strict_points
from wire import ROOT, now, read, serial, save, sha
from roll_seal import require
from roll_run import bank

B=Path(__file__).resolve().parent
OLD=ROOT/'rollout-single-1214-20261222'
EAD=ROOT.parent/'ead-v4-dsh-deepseek-25-20261220'
V4='d5ce0fbb36ecb30ca80ad7aeb4898f49b24fa48ef5f8e7b8ddc647594f1a0fea'
SOURCE='43fca202ef3769dc0599df53f458eeeaaf10c007e468dc52b3eb8d247b6780be'
from settings200 import TEMPS, ARMS, AUX, METHOD, RATES, CFG
FIRST=ROOT/'dsh-v4-rs200-official-20261223'
FIRST_ID='d584399f510ab35a64b0eb8e2d8d2e908d3956ed422ecb7d0353efe833b49318'
RELAY=ROOT/'dsh-v4-rs200-1214-20261223'
RELAY_ID='98f6c694c2618a38fb88bfe247de62d0d0b553b6512d9470cd85e284ad109144'
LAST=ROOT/'dsh-v4-full-1214-20261223'
LAST_ID='d8cf0c16df5dcf7723a665d341ad3adaf4ec1ea739ad1f31723bb09ea9eeae08'
TEMP=ROOT/'dsh-v4-temp75-official-20261223'
PREV=ROOT/'dsh-v4-fork-1214-20261223'
PREV_ID='0ca8e4ef7f0b3bd69267b383d9b93ad3604d6b5808e86d013e6b5aa7e0b5d5c5'

def locks():
    os.umask(0o077)
    held=[]
    for r in (B,FIRST,RELAY,LAST,TEMP,PREV,OLD,k.B,k.BASE,k.original.OLD,k.original.formal.PILOT):
        f=(r/'campaign.lock').open('a')
        fcntl.flock(f,fcntl.LOCK_EX | fcntl.LOCK_NB)
        held.append(f)
    return held

def require_mini_off():
    first=read(FIRST/'validation.json')
    require(first['plan']==FIRST_ID and first['passed'] is False and first['calls']==15 and not (FIRST/'runs').exists()
            and all(sha((FIRST/k).read_bytes())==v for k,v in first['hashes'].items()),'prior validation drift')
    prior_relay=read(RELAY/'state.json')
    require(prior_relay['plan']==RELAY_ID and not prior_relay['active']
            and prior_relay['phase']=='needs_review','relay still active')
    last=read(LAST/'state.json')
    require(last['plan']==read(LAST/'USER-STOP')['plan']==LAST_ID and last['phase']=='paused'
            and not last['active'] and read(LAST/'turns200/policy.json')['turns']==200,'previous run changed')
    require(not read(TEMP/'state.json').get('active') and read(TEMP/'design.json')['turns']==75,'temperature run active')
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
    require(sha(bank.SEAL.read_bytes())==old['memory_lock'],'bank changed')
    mem=bank.memories(bank.mkplan())
    require(len(mem)==30 and not set(mem).intersection(read(bank.PAIRS).values()) and
            all(sha(v.encode())==old['memory'][t]['sha'] for t,v in mem.items()),'memory mismatch')
    pts=old['points']
    origin=read(LAST/'design.json')
    require(origin.pop('id')==LAST_ID==sha(serial(origin)) and origin['points']==pts and
            origin['v4']==V4 and origin['cfg']==old['cfg'] and origin['samples']==1,'different seeds')
    require(B.name=='dsh-v4-rs200-official-20261223-r2' and old['repeats']==10,'wrong deployment')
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
    # Each matched triplet is queued together. Rotate the launch order across repeats.
    jobs=[]
    for n in range(10):
        for idx,pt in enumerate(pts):
            sh=(n+idx)%len(ARMS)
            jobs.extend([pt['id'],n,a] for a in ARMS[sh:]+ARMS[:sh])
    require(set(map(tuple,jobs))==set(map(tuple,origin['jobs'])),'different roster')
    require(len(pts)==5 and len(jobs)==150 and set(map(tuple,jobs))==
            {(p['id'],n,a) for p in pts for a in ARMS for n in range(10)},'bad roster')
    require(old['seconds']==7200 and old['turns']==32 and old['max_tokens']==16384 and old['samples']==1,'config drift')
    relay=read(RELAY/'design.json')
    require(relay.pop('id')==RELAY_ID==sha(serial(relay)) and relay['jobs']==jobs and relay['points']==pts
            and relay['v4']==V4 and relay['temperature']==TEMPS and relay['auxiliary_temperature']==AUX
            and (relay['turns'],relay['seconds'],relay['workers'],relay['api_slots'],relay['maxRequests'],relay['maxTools'],
                 relay['max_tokens'],relay['samples'])==(200,7200,8,4,400,600,16384,1),'not the same comparison')
    design={n:old[n] for n in ('max_tokens','cfg','memory_lock','api_slots','samples','repeats','workers','seconds',
                               'points','cohorts','rng','price_cny')}
    design.update(experiment=B.name,previous=RELAY_ID,prior_validation=FIRST_ID,cfg=CFG,price_cny=list(RATES),validation='All 15 first decisions, no execution, JSON correction consumes one further decision at same temperature, no grade transfer',seed_plan=SOURCE,arms=list(ARMS),jobs=jobs,temperature=TEMPS,auxiliary_temperature=AUX,methods=METHOD,
        dsh=p['dsh'],v4=V4,maxRequests=400,maxTools=600,turns=200,cap=None,batch_ceiling_cny=None,
        memory={t['task']:old['memory'][t['task']] for t in pts},inherited=[],
        method='Fresh independent rollouts, one draw per decision, ten per point/arm, no score reuse or best-of selection.',
        sources={str(f.relative_to(ROOT)):sha(f.read_bytes()) for f in [ROOT/'wire.py',ROOT/'route.py',ROOT/'roll_seal.py',ROOT/'roll_run.py',
           ROOT/'env_swe.py',ROOT/'evaluator/official.py',ROOT/'data/tasks.json',B/'route.yml',*B.glob('*.mjs'),*B.glob('*.py')]},
        external={str(f):sha(f.read_bytes()) for f in (EAD/'route.yml',TEMP/'official_route.py',EAD/'support/review-client.mjs')})
    require((B/'official_route.py').read_text().strip()==(TEMP/'official_route.py').read_text().strip(),'different official route')
    design['id']=sha(serial(design))
    if (B/'design.json').exists():require(design==read(B/'design.json'),'sealed deployment changed')
    return design,mem

if __name__=='__main__':
    handles=locks()
    p,_=prepare()
    print(now(),p['dsh'],p['v4'],len(p['jobs']),p['batch_ceiling_cny'],[x['task'] for x in p['points']])
