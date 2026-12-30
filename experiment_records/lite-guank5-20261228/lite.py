"""Small, one-shot paired pilot. Historical official scores never enter the worker."""
import os, sys, fcntl, tempfile
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
from collections import Counter
from infra_tb import save,read,now,serial,sha,route,redact
import host, fork_gate as gate, points_mix, limit200
from fork_gate import require
from settings200 import CFG,TEMPS,AUX,CAP,ARMS
B=Path(__file__).resolve().parent
H=B.parent/'hard-fork-relay-20261224'
ORIG='5fa5fdbda6d748b3e73c0d5610c5fa310ac2957cbde8033735128426175fed7e'
HANDOFF='241341086047649fa9f96f43dba0c1a7de1e79dacde5c75a53632af88a776830'
LITE='d9b934ca2adf041e3e852b1e48c0ee68e8da114dfe6fde646482d74e2df1f741'
PREVIOUS='10ac10ac5e07ea1bd425e40bf0dcdbf15eed33907722af5faecb97cac588a57b'
F=B.parent/'flow-guank5-20261228'
def seed_job(p,ctl,smoke):
    # Match the local route sampling variate, without reusing the experiment or job id.
    return sha(serial([PREVIOUS,p['id'],'delta_v4d_flow',ctl['repeat'],smoke]))

def prior(point):
    # Earliest scored primary repeat. Only if the primary never scored use the handoff.
    name=point['task']
    for folder,plan in [('runs/*',ORIG),('restarts/*/*',HANDOFF)]:
        rows=[]
        for r in H.glob(folder+'/result.json'):
            d=r.parent
            j=read(d/'job.json')
            if j['task']==name and j['arm']=='delta_v4':
                rows.append((j['repeat'],str(d),d,j))
        if rows:break
    rep,_,d,j=min(rows)
    result=read(d/'result.json')
    i=read(d/'audit/device/identity.json')
    a=read(d/'audit/official.json')
    ph=[x for x in host.lines(d/'physical.jsonl') if x['event']!='start']
    temp=TEMPS[name]
    require(j['experiment']==i['experiment']==plan and i['source']==host.BASE_V4 and
            j['point']==point['id']==i['point'] and j['cfg']==CFG and i['profile']==gate.profile() and
            i['solverTemperature']==temp and i['prefix']==sha(serial(point['records'])) and
            i['goal']==sha(point['instruction'].encode()) and result['score']==a['score'] in (0,1) and
            point['initial_sha']==result['initial_sha'] and point['image']==result['image'],'control mismatch '+name)
    require(ph and all(x['requested']==x['returned']==CFG['model'] and x['group']==CFG['group'] and
            x['event']=='ok' and not x['unknown'] and x['provider']=='RelayCore' and
            x['route']['peer']=='offline-peer-10.invalid' and not x['route']['fallback'] and
            x['thinking']=='disabled' and not x.get('reasoning_present') and
            x['temperature']==(temp if x['role'] in gate.SOLVER else AUX) for x in ph)
            and sum(x['tokens'] for x in ph)==result['tokens'],'control receipts '+name)
    return dict(task=name,repeat=rep,point=point['id'],cut=point['cut'],path=str(d.relative_to(H)),
                plan=plan,score=a['score'],tokens=result['tokens'],requests=len(ph),temperature=temp,
                observations=i['observations'],receipt_sha=sha((d/'physical.jsonl').read_bytes()))

def prepare():
    require(B.name=='lite-guank5-20261228' and B==Path.cwd() and host.V4==LITE and not gate.held(),'scope or hold')
    release=read(B/'release.json')
    for n,h in release.items():
        require((B/n).resolve()==B/n and sha((B/n).read_bytes())==h,'file drift '+n)
    old=read(H/'design.json')
    require(old['id']==ORIG==sha(serial({k:v for k,v in old.items() if k!='id'})) and
            old['cfg']==CFG and old['v4']==host.BASE_V4 and read(H/'verified.json')['plan']==ORIG
            and read(H/'verified.json')['initial_failed']==5,'wrong historical batch')
    require(all(old['files'][n]==h for n,h in read(B/'parent-files.json').items()),'harness ancestry')
    pts=points_mix.build()
    require(pts==read(H/'targets.json') and set(TEMPS)=={p['task'] for p in pts} and len(pts)==5,'cut drift')
    controls=[prior(p) for p in pts]
    design=dict(name=B.name,parent=ORIG,controls=controls,cfg=CFG,arms=list(ARMS),method='Delta v4D Lite',
        temperature=TEMPS,auxiliary_temperature=AUX,turns=CAP,maxRequests=400,maxTools=600,
        seconds=7200,cap=None,batch_ceiling_cny=None,workers=5,model_slots=4,repeats=1,source=LITE,
        profile=gate.profile(),release=sha(serial(release)),peer='offline-peer-10.invalid',fallback=False)
    other=read(F/'design.json')
    require(other['id']==PREVIOUS==sha(serial({k:v for k,v in other.items() if k!='id'})) and
            all(other[k]==v for k,v in design.items() if k not in {'name','method','source','release'}),
            'Flow controls or profile changed')
    for point,ctl in zip(pts,controls):
        sid=seed_job(point,ctl,False)
        candidates=[folder/sid for folder in (F/'runs',F/'recovery-02') if (folder/sid/'result.json').is_file()]
        require(len(candidates)==1,'expected one completed Flow control')
        d=candidates[0]
        identity=read(d/'audit/device/identity.json')
        require(identity['source']==other['source'] and identity['config']['branchSeed']==sha(sid.encode())
                and identity['observations']==ctl['observations'] and identity['point']==ctl['point']
                and identity['experiment']==PREVIOUS and identity['solverTemperature']==ctl['temperature'],
                'unpaired branch '+ctl['task'])
    design['seed_parent']=PREVIOUS
    design['id']=sha(serial(design))
    limit200.install()
    gate.initialize(design)
    return design,pts

def make(p,ctl,plan,smoke):
    jid=sha(serial([plan['id'],p['id'],'delta_v4d_lite',ctl['repeat'],smoke]))
    return dict(id=jid,seedJob=seed_job(p,ctl,smoke),experiment=plan['id'],point=p['id'],task=p['task'],benchmark=p['benchmark'],
            workspace='/app',source=LITE,repeat=ctl['repeat'],arm='delta_v4',method=plan['method'],
            solver_temperature=ctl['temperature'],phase='smoke' if smoke else 'formal',cfg=CFG,wall=7200,
            prefix_seconds=0,prefix_requests=0,prefix_spent=0,prefix_tokens=0,attempt=1)

def verify(d,j,ctl,offline):
    i=read(d/'audit/device/identity.json')
    require(i['source']==LITE and i['config']['routeDiversity'] is True and
            j['seedJob']!=j['id'] and i['config']['branchSeed']==sha(j['seedJob'].encode()) and i['observations']==ctl['observations'] and
            i['solverTemperature']==ctl['temperature'] and i['experiment']==j['experiment'],'worker identity')
    if offline:
        require(not (d/'physical.jsonl').exists() and read(d/'audit/official.json')['score']==0 and
                read(d/'meter.json')['physical']==0,'smoke must be offline')
    else:
        ph=host.lines(d/'physical.jsonl')
        end=[x for x in ph if x['event']!='start']
        require(len(end)>0 and not any(x.get('unknown') for x in end) and
                Counter(x['uid'] for x in ph if x['event']=='start')==
                Counter(x['uid'] for x in end if x['posted']) and
                sum(x.get('tokens',0) for x in end)==read(d/'meter.json')['tokens'],'meter mismatch')
    return sha((d/'audit/device/identity.json').read_bytes())

def perform(plan,pt,ctl,root,smoke):
    j=make(pt,ctl,plan,smoke)
    require(not gate.held(),'held')
    d=root/j['id']
    d.mkdir(mode=0o700,exist_ok=False)
    save(d/'job.json',j)
    print('START',now(),j['phase'],j['task'],j['solver_temperature'],flush=True)
    try:
        r=host.run(d,pt,j,None)
        proof=verify(d,j,ctl,smoke)
        save(d/'result.json',dict(r,method=plan['method'],identity_sha=proof))
        print('END',j['task'],r['score'],r['tokens'],flush=True)
        return r['score']
    except Exception as e:
        msg=redact(str(e))
        save(d/'engineering.json',dict(at=now(),error=msg,kind=type(e).__name__))
        print('ERROR',j['task'],msg,flush=True)
        return None

def run(mode):
    lock=(B/'controller.lock').open('a')
    fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
    require(mode in ('smoke','launch') and not (B/'runs').exists(),'invalid or already started')
    plan,pts=prepare()
    ctl=plan['controls']
    if mode=='smoke':
        folder=Path(tempfile.mkdtemp(dir=B,prefix='smoke-'))
        save(B/'design.json',plan)
        print('HISTORICAL',[(c['task'],c['score'],c['tokens']) for c in ctl],flush=True)
        with ThreadPoolExecutor(4) as pool:
            grades=list(pool.map(lambda z:perform(plan,*z,folder,True),zip(pts,ctl)))
        require(grades==[0]*5,'missing offline zero')
        save(B/'verified.json',dict(plan=plan['id'],folder=folder.name,zero=5,physical=0,at=now()))
        print('READY',plan['id'])
        return
    proof=read(B/'verified.json')
    require(read(B/'design.json')==plan and proof['plan']==plan['id'] and proof['zero']==5,'missing smoke')
    for p,c in zip(pts,ctl):
        j=make(p,c,plan,True)
        d=B/proof['folder']/j['id']
        require(read(d/'job.json')==j and verify(d,j,c,True)==read(d/'result.json')['identity_sha'],'offline input')
    require(route._peer is None and route.LONDON_PIN==plan['peer'],'route state')
    route._peer=plan['peer']
    con,rt=route.connect('/v1/chat/completions')
    try:
        require(rt['peer']==con.sock.getpeername()[0]==plan['peer'] and not rt['fallback'] and
                len(rt['origins'])==2 and all(x['ip']==rt['peer'] and x['country']=='GB' and x['city']=='London'
                                             for x in rt['origins']),'unknown ingress')
    finally:con.close()
    require(not gate.held(),'held')
    folder=B/'runs'
    folder.mkdir(mode=0o700)
    save(B/'start.json',dict(at=now(),pid=os.getpid(),plan=plan['id'],route=rt,
            jobs=[make(p,c,plan,False) for p,c in zip(pts,ctl)]))
    with ThreadPoolExecutor(plan['workers']) as pool:
        grades=list(pool.map(lambda z:perform(plan,*z,folder,False),zip(pts,ctl)))
    save(B/'end.json',dict(plan=plan['id'],at=now(),paid_jobs=len(grades),graded=5-grades.count(None),
                           passed=grades.count(1),engineering=grades.count(None)))

if __name__=='__main__':
    os.umask(0o077)
    run(sys.argv[1])
