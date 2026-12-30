"""SWE clean60 handoff. Only new high-temperature Solver requests change."""
from pathlib import Path
from collections import Counter
import fcntl,os,sys,time,subprocess,json
from clean60 import d, gate, FP, IDS, host, repair, precheck, smoke
from pinned import B,ROOT,read,save,sha,serial,require,now,locks,require_mini_off,bank
import isolation,settings200
A=ROOT/'swe-verified-r2-clean60-20261224'
REF='7aeffc9afb1f7efe2a0ea1ac0c72e4f32a7b6ba9a47509539a9be20922c6bbc4'
PROFILE='92bc009990c1be09d8a23babdc9dedf930225a1d1b5c4af9ed169054d334e84a'
CLAIM=read(B/'transition.json')
def held():
    return gate.held() or any((A/f).exists() for f in ('HOLD','STOP','USER-STOP','DRAIN','PAID_START_HOLD'))
def prepare14():
    require(B==Path.cwd()==ROOT/'swe-verified-r2-clean60-t14-20261224' and not held(),'wrong directory or held')
    require_mini_off()
    p=read(A/'design.json')
    require(p.pop('id')==REF==sha(serial(p))==read(A/'verified.json')['plan'],'old plan')
    profile=read(B/'profile.json')
    require(profile.pop('id')==PROFILE==sha(serial(profile))==CLAIM['profile'] and
            CLAIM['parent']==REF==profile['parent'] and len(p['jobs'])==len(set(map(tuple,p['jobs'])))==60
            and CLAIM['reserved'] in p['jobs'] and CLAIM['reserved'][2]=='high','reservation')
    require(p['temperature']==dict(delta_v4=1.2,high=1.6,rb=1.2)
            and settings200.TEMPS==profile['temperature']==dict(delta_v4=1.2,high=1.4,rb=1.2)
            and (p['workers'],p['api_slots'],p['turns'],p['maxRequests'],p['maxTools'],p['seconds'],
                 p['samples'],p['repeats'],p['max_tokens'],p['auxiliary_temperature'])==(8,4,200,400,600,7200,1,10,16384,.3)
            and p['cfg']==profile['cfg']==settings200.CFG and p['v4']==host.V4,'condition mismatch')
    for name,h in p['local_files'].items():
        data=(A/name).read_bytes()
        require(sha(data)==h,'source drift')
        if name=='settings200.py':data=data.replace(b"'high':1.6",b"'high':1.4")
        if name=='conditions.mjs':data=data.replace(b"arm === 'high' ? 1.6",b"arm === 'high' ? 1.4")
        require((B/name).read_bytes()==data and sha(data)==profile['local_files'][name],'unexpected runtime changes')
    for name,h in p['sources'].items():require(sha((ROOT/name).read_bytes())==h,'upstream drift')
    for name,h in p['external'].items():require(sha(Path(name).read_bytes())==h,'upstream runtime drift')
    mem=bank.memories(bank.mkplan())
    require(sha(bank.SEAL.read_bytes())==p['memory_lock'],'bank drift')
    for pt in p['points']:
        task=pt['task']
        require(IDS[pt['id']]==task and pt in host.DESIGN['points'] and
                sha(mem[task].encode())==p['memory'][task]['sha'],'point drift')
        z=read(A/'zero'/pt['id']/'verified.json')
        require(z['task']==task and z['score']==0 and z['patch_sha256']==pt['patch'],'seed grade')
        if not (B/'zero'/pt['id']/'verified.json').exists():save(B/'zero'/pt['id']/'verified.json',z)
        require(read(B/'zero'/pt['id']/'verified.json')==z,'seed receipt')
    p.update(experiment=B.name,temperature=settings200.TEMPS,parent=REF,profile=PROFILE,
        local_files=dict(profile['local_files'],**{'handoff.py':sha(Path(__file__).read_bytes())}),
        change='High solver 1.4. Allocation in assignment.json only. Keep old grades and active trials unchanged.')
    p['id']=sha(serial(p))
    if (B/'design.json').exists():require(read(B/'design.json')==p,'design drift')
    else:save(B/'design.json',p)
    return p,mem

# Validate old format failures in the unmodified 1.6 environment. No model or grader calls.
OLD_AUDIT="""
from clean60 import d,read,B,repair,observations
import json
d.plan=read(B/'design.json')
d.points={x['id']:x for x in d.plan['points']}
d.observations=observations(d.plan)
repair.PLAN=d.plan['id']
allowed,other=repair.candidates()
print(json.dumps({'plan':d.plan['id'],'eligible':list(allowed.values()),'other':other}))
"""
def reservation():
    k,n,a=CLAIM['reserved']
    source=A/'runs'/k/str(n)/a
    archived=B/'reservation'
    require(source.exists()!=archived.exists(),'reservation missing or duplicate')
    slot=source if source.exists() else archived
    require(slot.resolve()==slot and read(slot/'ownership.json')==CLAIM and
            read(slot/'attempt-01/job.json')==CLAIM['trial'] and
            {str(f.relative_to(slot)) for f in slot.rglob('*')}=={'ownership.json','attempt-01','attempt-01/job.json'},
            'slot in use')
    return source,archived
def eligible(p,final=False):
    reservation()
    env=dict(os.environ,PYTHONPATH=str(A)+os.pathsep+str(ROOT))
    v=subprocess.run([sys.executable,'-B','-c',OLD_AUDIT],env=env,cwd=A,capture_output=True,text=True)
    require(v.returncode==0,'parent audit '+v.stderr[-220:])
    doc=json.loads(v.stdout.splitlines()[-1])
    require(doc['plan']==REF,'wrong old audit')
    valid={tuple(x['job']):x for x in doc['eligible']}
    jobs=[];retry=[];preserved=[];other=[];running=[]
    for j in p['jobs']:
        k,n,a=j
        folders=sorted((A/'runs'/k/str(n)/a).glob('attempt-*'))
        if j==CLAIM['reserved'] or not folders:
            jobs.append(j);continue
        f=folders[-1]
        if (f/'official.json').exists():
            z=read(f/'official.json')
            require(sum((r/'official.json').exists() for r in folders)==1 and z['score'] in (0,1)
                    and [z['point'],z['repeat'],z['arm']]==j and z['plan']==REF
                    and sha((f/'workspace.diff').read_bytes())==z['patch_sha256'],'wrong grade')
            preserved.append(dict(job=j,path=str(f.relative_to(A)),receipt=sha((f/'official.json').read_bytes()),score=z['score']))
        elif tuple(j) in valid:
            require(len(folders)==1 and not (f/'solved.json').exists() and not (f/'official.json').exists()
                    and all(sha((f/q).read_bytes())==h for q,h in valid[tuple(j)]['hashes'].items()),'changed retry')
            retry.append(j)
        elif (f/'interruption.json').exists() or (f/'assessment-error.json').exists():other.append(j)
        else:running.append(j)
    require(len(jobs)+len(retry)+len(preserved)+len(other)+len(running)==60 and (not final or not running),'unsettled old attempts')
    return dict(plan=p['id'],parent=REF,at=now(),fresh=jobs,repair=retry,retained=preserved,excluded=other,
                in_flight=running,proof=doc)

def check(p):
    smoke(p)
    precheck(p)
    preview=eligible(p)
    require(CLAIM['reserved'] in preview['fresh'] and not set(map(tuple,preview['excluded']))&set(map(tuple,preview['repair'])),'overlap')
    save(B/'preview.json',preview)
    print('Temperature profile',p['temperature'],'plan',p['id'])
    print('fresh',Counter(j[2] for j in preview['fresh']),'verified restart',Counter(j[2] for j in preview['repair']),
          'held',len(preview['excluded']),'active',len(preview['in_flight']))
def transmit_guard(p):
    send=gate.client.call
    def guarded(folder,meta,cfg,msg,deadline=None):
        require(not held(),'stopped')
        if meta['role'] in gate.SOLVER:
            key=next(k for k,v in IDS.items() if v==meta['task'])
            require(meta['temperature']==p['temperature'][meta['arm']],'temperature drift')
            if meta['step']==0:
                require(p['initial'][key+'/'+meta['arm']]==sha(serial(msg)),'initial input drift')
        else:require(meta['temperature']==.3,'aux change')
        result,r=send(folder,meta,cfg,msg,deadline)
        if r.get('done') and r.get('http')==200 and (r.get('returned')!='deepseek-flash' or r.get('fingerprint')!=FP):
            gate._halt('model-fingerprint-changed',r)
            return None,dict(r,error='model mismatch')
        return result,r
    gate.client.call=guarded
def guarded_dispatch(p,doc):
    require(not (B/'runs').exists() and not (B/'assignment.json').exists() and not held(),'already launched or held')
    precheck(p)
    source,archived=reservation()
    if source.exists():source.rename(archived)
    require(eligible(p,True)['fresh']==doc['fresh'],'queue drift')
    save(B/'assignment.json',doc)
    save(B/'launched.json',dict(at=now(),pid=os.getpid(),plan=p['id'],fresh=len(doc['fresh']),recovery=len(doc['repair'])))
    (B/'dispatch.pid').write_text(str(os.getpid())+'\n')
    transmit_guard(p)
    repair.PLAN=p['id']
    def wave(tasks,name):
        require(not held() and all(j in doc['fresh']+doc['repair'] for j in tasks),'forbidden branch')
        d.plan=dict(p,jobs=tasks)
        d.emit(event='dispatch_wave',wave=name,pid=os.getpid(),count=len(tasks),plan=p['id'])
        return d.dispatch() if tasks else 'complete'
    phase=wave(doc['fresh'],'first')
    if not held():
        valid,unknown=repair.candidates()
        # Each logical item gets at most one restart, including any prior 1.6 interruption.
        require(all(list(k) in doc['fresh'] and list(k) not in doc['repair'] for k in valid),'repeated attempt')
        repair.retry=valid
        save(B/'handoff.json',dict(plan=p['id'],at=now(),old=doc['repair'],new=list(valid.values()),quarantine=unknown))
        prior={f:sha(f.read_bytes()) for f in (B/'runs').glob('*/*/*/attempt-*/official.json')}
        d.inspect=repair.inspect
        if valid or doc['repair']:repair.feedback.install()
        phase=wave(doc['fresh']+doc['repair'],'verified_restarts')
        require(all(sha(f.read_bytes())==h for f,h in prior.items()),'prior score changed')
    require(all(sha((A/v['path']/'official.json').read_bytes())==v['receipt'] for v in doc['retained']),'old grade changed')
    save(B/'finish.json',dict(at=now(),plan=p['id'],phase=phase,held_old=doc['excluded'],
        totals=Counter(d.inspect(j)[0] for j in doc['fresh']+doc['repair'])))
def handoff(p):
    require(read(B/'preview.json')['plan']==p['id']==read(B/'verified.json')['plan'] and
            not (B/'waiting.json').exists() and not (B/'runs').exists(),'unchecked or duplicate')
    save(B/'waiting.json',dict(pid=os.getpid(),at=now(),plan=p['id'],parent_pid=CLAIM['pid']))
    with (A/'campaign.lock').open('r') as lock:
        while True:
            require(not held(),'stop')
            try:fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
            except BlockingIOError:
                time.sleep(12);continue
            break
        require(not held() and Path('/proc',str(CLAIM['pid']),'cwd').resolve()!=A and
                read(A/'launched.json')['plan']==REF and read(A/'launched.json')['pid']==CLAIM['pid'],'wrong owner')
        more=locks()
        require(prepare14()[0]==p,'runtime drift')
        doc=eligible(p,True)
        guarded_dispatch(p,doc)

if __name__=='__main__':
    os.umask(0o077)
    require(sys.argv[1:] in (['check'],['wait']),'check|wait')
    with (B/'transition.lock').open('a') as lk:
        fcntl.flock(lk,fcntl.LOCK_EX|fcntl.LOCK_NB)
        d.plan,d.mem=prepare14()
        d.points={x['id']:x for x in d.plan['points']}
        d.carried={}
        gate.initialize(d.plan)
        isolation.install()
        if sys.argv[1]=='check':check(d.plan)
        else:handoff(d.plan)
