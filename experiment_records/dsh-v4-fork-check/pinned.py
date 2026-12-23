"""Bind a fresh DSH experiment to the old public prefixes, never to old scores."""
from pathlib import Path
import fcntl, math, os, subprocess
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

def locks():
    os.umask(0o077)
    held=[]
    for r in (B,OLD,k.B,k.BASE,k.original.OLD,k.original.formal.PILOT):
        f=(r/'campaign.lock').open('a')
        fcntl.flock(f,fcntl.LOCK_EX | fcntl.LOCK_NB)
        held.append(f)
    return held

def require_mini_off():
    st=read(OLD/'state.json')
    require(st['plan']==read(OLD/'USER-STOP')['plan']==SOURCE and not st['active'] and
            st['phase']=='paused' and not Path('/proc',str(st['pid'])).exists(),'mini not stopped')
    require(not any((r/s).exists() for r in (ROOT,B) for s in ('STOP','USER-STOP','PAID_START_HOLD','DRAIN')),'stopped')

def prepare():
    require_mini_off()
    old=read(OLD/'design.json')
    require(old.pop('id')==SOURCE==sha(serial(old)) and old['cfg']==k.CFG,'wrong mini release')
    require(all(sha((ROOT/f).read_bytes())==h for f,h in old['sources'].items()),'archival code changed')
    old_spend=math.ceil(max(k.spent(OLD),read(OLD/'state.json')['accounted_bound_cny'])*1e8)/1e8
    left=math.floor((old['batch_ceiling_cny']-old_spend)*1e8)/1e8
    prior=sum(old[n] for n in ['pilot_accounted_cny','previous_accounted_cny','previous_three_draw_accounted_cny','stopped_accounted_cny'])
    require(0<left<=28.57774175 and prior+old_spend+left<=100.000000001,'budget drift')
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
    design={n:old[n] for n in ('max_tokens','cfg','memory_lock','api_slots','samples','repeats','workers','seconds',
                               'turns','cap','points','cohorts','rng','price_cny')}
    design.update(experiment=B.name,previous=SOURCE,arms=list(ARMS),jobs=jobs,temperature=dict(delta_v4=.3,high=1.,rb=.3),
        dsh=p['dsh'],v4=V4,maxRequests=400,maxTools=600,previous_bound_cny=prior+old_spend,batch_ceiling_cny=left,
        memory={t['task']:old['memory'][t['task']] for t in pts},inherited=[],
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
