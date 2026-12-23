"""Preserve only proven voluntary DSH submissions. Restart cutoff branches on sealed images."""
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
ARMS=('delta_v4','high','rb')
PREV=ROOT/'dsh-v4-fork-1214-20261223'
PREV_ID='0ca8e4ef7f0b3bd69267b383d9b93ad3604d6b5808e86d013e6b5aa7e0b5d5c5'

def locks():
    os.umask(0o077)
    held=[]
    for r in (B,PREV,OLD,k.B,k.BASE,k.original.OLD,k.original.formal.PILOT):
        f=(r/'campaign.lock').open('a')
        fcntl.flock(f,fcntl.LOCK_EX | fcntl.LOCK_NB)
        held.append(f)
    return held

def require_mini_off():
    prior=read(PREV/'state.json')
    require(prior['plan']==read(PREV/'USER-STOP')['plan']==PREV_ID and not prior['active']
            and prior['phase']=='paused','old DSH not drained')
    st=read(OLD/'state.json')
    require(st['plan']==read(OLD/'USER-STOP')['plan']==SOURCE and not st['active'] and
            st['phase']=='paused' and not Path('/proc',str(st['pid'])).exists(),'mini not stopped')
    require(not any((r/s).exists() for r in (ROOT,B) for s in ('STOP','USER-STOP','PAID_START_HOLD','DRAIN')),'stopped')

def migrate(jobs,pts):
    old=read(PREV/'design.json')
    require(old.pop('id')==PREV_ID==sha(serial(old)) and old['turns']==32 and old['jobs']==jobs
            and old['v4']==V4 and old['points']==pts and old['cfg']==k.CFG,'prior plan drift')
    retained=[]; cutoff=[]; interrupted=[]; fresh=[]
    points={p['id']:p for p in pts}
    stopped=read(PREV/'USER-STOP')['state']['active']
    for j in jobs:
        key,n,a=j
        point=points[key]
        root=PREV/'runs'/key/str(n)/a
        ds=sorted(root.glob('attempt-*'))
        if not ds:
            fresh.append(j)
            continue
        d=ds[-1]
        require(d.resolve()==d and not any((v/'official.json').exists() for v in ds[:-1]),'invalid prior slot')
        if not (d/'official.json').is_file():
            require(j in stopped and (d/'interruption.json').is_file() and not (d/'solved.json').exists(),'review nonterminal')
            interrupted.append(j)
            continue
        r=read(d/'solved.json');g=read(d/'official.json');m=read(d/'meter.json')
        require(g['plan']==r['plan']==PREV_ID and g['task']==r['task']==point['task'] and
                all([e['point'],e['repeat'],e['arm']]==j for e in (g,r)) and g['score'] in (0,1) and
                g['patch_sha256']==r['patch_sha']==sha((d/'workspace.diff').read_bytes()) and
                not r['offline'] and not m['failed'] and m['solver']==r['turns'] and
                (r['image'],r['tmp'],r['git'],r['history'],r['base_patch'])==
                tuple(point[x] for x in ('image','tmp','git','history_hash','patch')),'prior record changed')
        if r['limit']=='solver_turns':
            require(r['turns']==32 and m['limit']=='solver_turns' and r['status']=='LimitsExceeded','bad cutoff')
            cutoff.append(j)
        else:
            require(r['status']=='Submitted' and not r['limit'] and not m['limit'] and r['exit']==0,'unproven submission')
            retained.append(dict(job=j,score=g['score'],directory=str(d.relative_to(PREV)),
                hashes={name:sha((d/name).read_bytes()) for name in ('official.json','solved.json','meter.json','physical.jsonl')}))
    require(list(map(len,(retained,cutoff,interrupted,fresh)))==[19,96,8,27],'unexpected migration')
    return retained,cutoff,interrupted,fresh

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
    jobs=[[i,n,'delta_v4' if a=='delta' else a] for i,n,a in old['jobs']]
    require(len(pts)==5 and len(jobs)==150 and set(map(tuple,jobs))==
            {(p['id'],n,a) for p in pts for a in ARMS for n in range(10)},'bad roster')
    require(old['seconds']==7200 and old['turns']==32 and old['max_tokens']==16384 and old['samples']==1,'config drift')
    kept,cutoff,interrupted,fresh=migrate(jobs,pts)
    design={n:old[n] for n in ('max_tokens','cfg','memory_lock','api_slots','samples','repeats','workers','seconds',
                               'points','cohorts','rng','price_cny')}
    design.update(experiment=B.name,previous=PREV_ID,seed_plan=SOURCE,arms=list(ARMS),jobs=jobs,temperature=dict(delta_v4=.3,high=1.,rb=.3),
        dsh=p['dsh'],v4=V4,maxRequests=400,maxTools=600,turns=None,cap=None,batch_ceiling_cny=None,
        memory={t['task']:old['memory'][t['task']] for t in pts},inherited=kept,
        restart_from_seed=cutoff,interrupted=interrupted,unstarted=fresh,
        method='DSH fresh sessions on verified SWE fork images with matching shell observations. No mini agent state or score inherited. High uses fixed temperature, one sample. RB uses frozen top-1 retrieved memory only.',
        sources={str(f.relative_to(ROOT)):sha(f.read_bytes()) for f in [ROOT/'wire.py',ROOT/'route.py',ROOT/'roll_seal.py',ROOT/'roll_run.py',
           ROOT/'env_swe.py',ROOT/'evaluator/official.py',ROOT/'data/tasks.json',*B.glob('*.mjs'),*B.glob('*.py')]},
        external={str(f):sha(f.read_bytes()) for f in (EAD/'deep.py',EAD/'route.yml',EAD/'support/review-client.mjs')})
    design['id']=sha(serial(design))
    if (B/'design.json').exists():require(design==read(B/'design.json'),'sealed deployment changed')
    return design,mem

if __name__=='__main__':
    handles=locks()
    p,_=prepare()
    print(now(),p['dsh'],p['v4'],len(p['jobs']),p['batch_ceiling_cny'],[x['task'] for x in p['points']])
