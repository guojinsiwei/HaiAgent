"""Replay five new SWE-Verified points, three arms with the R2 launch and recovery protocols."""
from collections import Counter
import fcntl,os,sys
from pathlib import Path
import dispatch as d
import isolation
from pinned import B,ROOT,OLD,sha,read,save,serial,now,require,bank,locks,require_mini_off
from preflight import exercise,host,gate,ARMS
from maintenance import managed as repair

P=ROOT/'dsh-v4-rs200-official-20261223-r2'
ORIG='2d5271c245ab379230e483e28c6fe1746a187f5b4160164d1a88fef446b038f5'
FP='73542ed2c8053d571c85d712aa4ac397'
import strict_points as strict
import settings200
import time
import subprocess
DISPATCH='swe-verified-r2-extra5-20261224'
ORDER=(5840,4661,7205,4970,20438)
def load_points():
    strict.B=B
    strict.rp.LIMIT=250
    packages=read(B/'packages.json')
    pts=[]
    for n in ORDER:
        z=strict.validate(read(B/('point-'+str(n)+'.json')))
        path=B/'points'/z['id']
        require(z['id']==z['prefix_sha256'][:16] and z['task'].endswith('-'+str(n)) and
                z['origin']['turns']>z['cut']+1 and z['cut']==z['evidence'][-1] and z['origin']['score']==0,'fork identity')
        shell=read(path/'prefix.json')['prefix']
        require(all(i in {t['index'] for t in shell} for i in z['evidence']) and
                shell[-1]['scopeAfter']=='sha256:'+z['patch'] and shell[-1]['index']==z['cut'],'fork state')
        require(all(b'/opt/miniconda3/pkgs' not in (path/f).read_bytes() for f in ('tmp.tar','base.diff','prefix.json')),'cache exposure')
        for image in (z['image'],z['base_image']):
            require(subprocess.check_output(['docker','image','inspect','--format','{{.Id}}',image],text=True).strip()==image,'snapshot drift')
        ver=packages[z['task']]
        require(ver['cache_empty'] and not ver['other_copies'] and not ver['cached_source'] and ver['non_ancestor_count']=='0','unverified source')
        pts.append(z)
    return pts

def prepare():
    require(B==Path.cwd()==ROOT/DISPATCH and not gate.held(),'wrong directory or hold')
    require_mini_off()
    p=read(P/'design.json')
    copy=read(B/'source.json')
    require(p.pop('id')==ORIG==sha(serial(p))==copy['parent'] and read(P/'state.json')['phase']=='complete','parent plan')
    require(p['temperature']==dict(delta_v4=1.2,high=1.6,rb=1.2) and p['auxiliary_temperature']==.3
            and p['cfg']==dict(group='DeepSeek official',model='deepseek-flash',account_reasoning=False)
            and p['arms']==list(ARMS)==['delta_v4','high','rb'] and gate.TEMPS==dict(delta_v4=1.2,high=1.3,rb=1.2)
            and not p['inherited'] and p['v4']==host.V4 and p['dsh']=='0.2.0-rc.2'
            and (p['workers'],p['api_slots'],p['turns'],p['maxRequests'],p['maxTools'],p['seconds'],
                 p['samples'],p['repeats'],p['max_tokens'])==(8,4,200,400,600,7200,1,10,16384),'settings')
    for name,h in p['sources'].items():require(sha((ROOT/name).read_bytes())==h,'parent drift '+name)
    for name,h in p['external'].items():require(sha(Path(name).read_bytes())==h,'external drift')
    for name,h in copy['files'].items():require(sha((B/name).read_bytes())==h,'staged file drift '+name)
    original=host.pins()
    pts=load_points()
    taskset={z['task'] for z in pts}
    require(len(pts)==len(taskset)==5 and not taskset.intersection(z['task'] for z in p['points']),'duplicate tasks')
    mem=bank.memories(bank.mkplan())
    sources=read(bank.PAIRS)
    require(sha(bank.SEAL.read_bytes())==p['memory_lock'] and not set(sources.values()).intersection(mem),'bank drift')
    memory={}
    for task in taskset:
        require(task in mem and sources[task]!=task and '/opt/miniconda3/pkgs' not in mem[task],'memory scope')
        memory[task]=dict(source=sources[task],sha=sha(mem[task].encode()))
        if task in original['memory']:
            require(all(original['memory'][task][k]==v for k,v in memory[task].items()),'memory drift')
    jobs=[]
    for n in range(10):
        for idx,z in enumerate(pts):
            shift=(n+idx)%len(ARMS)
            jobs.extend([z['id'],n,a] for a in ARMS[shift:]+ARMS[:shift])
    require(len(jobs)==150 and set(map(tuple,jobs))=={(z['id'],n,a) for z in pts for a in ARMS for n in range(10)},'roster')
    extra=['extend.py','source.json','isolation.py','new_points.py','finish4970.py','probe.py','stage.py','packages.json']
    p.update(experiment=B.name,parent=ORIG,jobs=jobs,points=pts,temperature=gate.TEMPS,memory=memory,
        cohorts={key:[v['id'] for v in pts if v['kind']==key] for key in sorted({v['kind'] for v in pts})},
        validation='Five held-out historical tasks relative to R2. 15 offline DSH checks. Enforce exact per-arm input hashes from verified.json at step 0.',
        change='All arms on new failures. High 1.3, Delta and RB 1.2. Masked Conda cache. One protocol repair after first wave.',
        fingerprint_reference=FP,local_files={**copy['files'],**{f:sha((B/f).read_bytes()) for f in extra}})
    p['id']=sha(serial(p))
    if (B/'design.json').exists():require(read(B/'design.json')==p,'plan drift')
    else:save(B/'design.json',p)
    host.OLD=B
    host.DESIGN=p
    return p,mem

def observations(p):
    off=read(B/'offline-check.json')
    require(off['verified']==p['id'] and not off['paid'] and len(off['checks'])==5 and
            [x['point'] for x in off['checks']]==[z['id'] for z in p['points']],'offline checks')
    for x in off['checks']:
        require(x['arms']==list(ARMS),'missing arm')
        for a in ARMS:
            folder=Path(off['root'])/x['point']/a
            proof=read(folder/'audit/isolation.json')
            ident=read(folder/'audit/device/identity.json')
            require(proof['solver']==proof['reviewer'] and proof['solver']['cache_empty'] and
                proof['solver']['readonly'] and not (folder/'physical.jsonl').exists() and
                ident['observations']==x['observations'] and ident['solverTemperature']==p['temperature'][a]
                and ident['experiment']==p['id'] and ident['point']==x['point'],'smoke mismatch')
    return {x['point']:x['observations'] for x in off['checks']}

def smoke(p):
    require(not (B/'runs').exists(),'already started')
    exercise(p,d.mem)
    obs=observations(p)
    actual={v['id']+'/'+a:sha(serial(gate.validation_inputs[(v['task'],a)])) for v in p['points'] for a in ARMS}
    require(len(actual)==15 and len(obs)==5,'missing preflight')
    save(B/'verified.json',dict(plan=p['id'],at=now(),inputs=actual,solver=15,reviewer=15,calls=0,
        offline=sha((B/'offline-check.json').read_bytes()),observations=obs))
    print('All 15 offline checks passed',p['id'],flush=True)

def protect_dns():
    route=gate.client.route
    prior=route._dns_proof
    def checked():
        for i in range(6):
            try:answer=prior()
            except route.RouteError as exc:
                if str(exc)!='Guangdong pin absent from official DNS chain' or i==5:raise
                print(now(),'no POST, retry missing pinned DNS answer',i+1,flush=True)
                time.sleep(3)
                continue
            require(route.PIN==answer['pinned']=='offline-peer-8.invalid' and route.PIN in answer['answers'],'wrong peer')
            return answer
    route._dns_proof=checked

def precheck(p):
    v=read(B/'verified.json')
    require(v['plan']==p['id'] and v['calls']==0 and v['offline']==sha((B/'offline-check.json').read_bytes()) and
            set(v['inputs'])=={z['id']+'/'+a for z in p['points'] for a in ARMS},'smoke drift')
    d.observations=observations(p)
    require(d.observations==v['observations'],'observations')
    protect_dns()
    con,rt=gate.client.route.connect()
    try:
        require(con.sock.getpeername()[0]==rt['peer']=='offline-peer-8.invalid' and rt['host']=='api.deepseek.com'
                and not rt['fallback'] and len(rt['origins'])==2 and gate.client.token(p['cfg']['group']),'provider')
    finally:con.close()
    save(B/'transport.json',dict(at=now(),proof=rt,plan=p['id']))

def drain(p):
    # A format-error streak may end a dispatch pass with new jobs still in the queue.
    # Continue only for confirmed protocol errors, never after a network or grading fault.
    while True:
        before=[j for j in p['jobs'] if d.inspect(j)[0]=='new']
        phase=d.dispatch()
        remaining=[j for j in p['jobs'] if d.inspect(j)[0]=='new']
        if not remaining or gate.held() or len(remaining)>=len(before):return phase
        for j in before:
            if j in remaining or d.inspect(j)[0]=='graded':continue
            f=sorted(d.dest(j).glob('attempt-*'))[-1]
            if not (f/'interruption.json').exists():return phase
            if read(f/'interruption.json')['error'] not in ('invalid tool','repeated invalid tool JSON','output_limit'):return phase
            r=host.lines(f/'physical.jsonl')[-1]
            if not r.get('done') or r.get('unknown') or not r.get('tokens'):return phase
        d.emit(event='pending_new_only',count=len(remaining))

def launch(p):
    require(not (B/'runs').exists() and not (B/'launched.json').exists() and not gate.held(),'duplicate')
    precheck(p)
    # Fail before executing any mismatched decision. Persist the actual provider response metadata.
    inputs=read(B/'verified.json')['inputs']
    send=gate.client.call
    def guarded(folder,meta,cfg,msg,deadline=None):
        require(meta['arm'] in ARMS and meta['phase']=='formal' and meta['plan']==p['id']
                and meta['temperature']==(p['temperature'][meta['arm']] if meta['role'] in gate.SOLVER else .3),'arm or temperature drift')
        if meta['role'] in gate.SOLVER and meta['step']==0:
            task=meta['task']
            key=next(z['id'] for z in p['points'] if z['task']==task)
            require(inputs[key+'/'+meta['arm']]==sha(serial(msg)),'first request drift')
        result,r=send(folder,meta,cfg,msg,deadline)
        if r.get('done') and r.get('http')==200 and (r.get('returned')!='deepseek-flash' or r.get('fingerprint')!=FP):
            gate._halt('model-fingerprint-changed',r)
            return None,dict(r,error='model mismatch')
        return result,r
    gate.client.call=guarded
    save(B/'launched.json',dict(at=now(),pid=os.getpid(),plan=p['id'],jobs=150))
    (B/'dispatch.pid').write_text(str(os.getpid())+'\n')
    d.emit(event='sealed',plan=p['id'],jobs=150,pid=os.getpid(),inherited=0)
    phase=drain(p)
    if phase=='needs_review' and not gate.held() and not any(d.inspect(j)[0]=='new' for j in p['jobs']):
        # Use the same bounded post-run repair as R2, after every active worker has exited.
        repair.PLAN=p['id']
        allowed,quarantine=repair.candidates()
        repair.retry=allowed
        save(B/'handoff.json',dict(plan=p['id'],retry=list(allowed.values()),quarantine=quarantine,at=now()))
        if allowed:
            prior={path:sha(path.read_bytes()) for path in (B/'runs').glob('*/*/*/attempt-*/official.json')}
            d.inspect=repair.inspect
            repair.feedback.install()
            phase=drain(p)
            require(all(sha(path.read_bytes())==h for path,h in prior.items()),'changed score')
    save(B/'finish.json',dict(plan=p['id'],phase=phase,at=now(),totals=Counter(d.inspect(j)[0] for j in p['jobs'])))

if __name__=='__main__':
    os.umask(0o077)
    require(sys.argv[1:] in (['smoke'],['run']),'smoke|run')
    handles=locks()
    parent_lock=(P/'campaign.lock').open('r')
    fcntl.flock(parent_lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
    d.plan,d.mem=prepare()
    d.points={x['id']:x for x in d.plan['points']}
    d.carried={}
    gate.initialize(d.plan)
    isolation.install()
    if sys.argv[1]=='smoke':smoke(d.plan)
    else:launch(d.plan)
