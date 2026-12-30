"""Replay five frozen SWE-Verified points (High solver 1.3 only) with the R2 launch and recovery protocols."""
from collections import Counter
import fcntl,os,sys
from pathlib import Path
import dispatch as d
import isolation
from pinned import B,ROOT,OLD,sha,read,save,serial,now,require,locks,require_mini_off
from preflight import exercise,host,gate,ARMS
from maintenance import managed as repair

P=ROOT/'dsh-v4-rs200-official-20261223-r2'
ORIG='2d5271c245ab379230e483e28c6fe1746a187f5b4160164d1a88fef446b038f5'
FP='73542ed2c8053d571c85d712aa4ac397'
IDS={'9247e7d875f11128':'pytest-dev__pytest-7324','bf87eea54538e74b':'pydata__xarray-4687',
     '1e3e3baae6313e82':'pylint-dev__pylint-7080','d228b05352511a21':'pydata__xarray-6599','819d7f5c6dc77b71':'pydata__xarray-7229'}
def prepare():
    require(B==Path.cwd()==ROOT/'swe-verified-r2-high13-20261224' and not gate.held(),'wrong run or on hold')
    require_mini_off()
    p=read(P/'design.json')
    copy=read(B/'source.json')
    require(p.pop('id')==ORIG==sha(serial(p))==copy['parent'] and read(P/'state.json')['phase']=='complete','parent identity')
    require(p['temperature']==dict(delta_v4=1.2,high=1.6,rb=1.2) and p['auxiliary_temperature']==.3
            and p['cfg']==dict(group='DeepSeek official',model='deepseek-flash',account_reasoning=False)
            and ARMS==('high',) and gate.TEMPS==dict(delta_v4=1.2,rb=1.2,high=1.3) and not p['inherited']
            and (p['workers'],p['api_slots'],p['turns'],p['maxRequests'],p['maxTools'],p['seconds'],
                 p['samples'],p['repeats'],p['max_tokens'])==(8,4,200,400,600,7200,1,10,16384),'profile drift')
    for name,h in p['sources'].items():require(sha((ROOT/name).read_bytes())==h,'parent drift '+name)
    for name,h in p['external'].items():require(sha(Path(name).read_bytes())==h,'external drift')
    for name,h in copy['files'].items():require(sha((B/name).read_bytes())==h,'staging drift '+name)
    inputs={};zero={}
    require({v['id']:v['task'] for v in p['points']}==IDS,'points')
    for x in p['points']:
        key=x['id']
        folder=OLD/'points'/key
        require(x in host.DESIGN['points'] and x['origin']['score']==x['pre_score']==0 and
                x['origin']['turns']>x['cut']+1,'bad fork')
        for f,k in [('tmp.tar','tmp'),('base.diff','patch'),('prefix.json','prefix_hash')]:
            blob=(folder/f).read_bytes()
            require(sha(blob)==x[k] and all(w not in blob for w in (b'/opt/miniconda3/pkgs',b'xarray-2025')),'seed drift')
        receipt=read(folder/'prior.json')
        require(receipt['score']==0 and receipt['patch_sha256']==x['patch'] and receipt['task']==x['task']
                and receipt['commit']==x['commit'] and receipt['tests']['FAIL_TO_PASS'][1]>0,'zero check')
        zero[key]=sha(serial(receipt))
        log=P/'validation'/key/'high'/'physical.jsonl'
        require(sha(log.read_bytes())==read(P/'validation.json')['hashes'][str(log.relative_to(P))],'validation drift')
        first=next(v for v in host.lines(log) if v.get('event')=='ok' and v.get('step')==0)
        require(first['endpoint']==gate.client.route.ENDPOINT and first['temperature']==1.6 and
                first['returned']==first['requested']=='deepseek-flash' and first['fingerprint']==FP,'prior profile')
        inputs[key+'/high']=first['initial_sha']
    queue=[j for j in p['jobs'] if j[2]=='high']
    require(len(queue)==50 and set(map(tuple,queue))=={(k,n,'high') for k in IDS for n in range(10)},'bad roster')
    p.update(experiment=B.name,parent=ORIG,jobs=queue,arms=list(ARMS),temperature=gate.TEMPS,
             methods={'high':p['methods']['high']},memory={},initial=inputs,zero=zero,
             validation='R2 recorded zero grades, first input hashes, native DSH smoke and cache isolation.',
             change='Only high solver 1.3. Keep R2 resource limits and one verified format repair.',
             fingerprint_reference=FP,local_files={**copy['files'],**{f:sha((B/f).read_bytes()) for f in ('high13.py','isolation.py','source.json')}})
    p['id']=sha(serial(p))
    if (B/'design.json').exists():require(read(B/'design.json')==p,'changed configuration')
    else:save(B/'design.json',p)
    return p,{}

def observations(p):
    off=read(B/'offline-check.json')
    require(off['verified']==p['id'] and not off['paid'] and off['checks']==[
        dict(v,arms=['high']) for v in read(P/'offline-check.json')['checks'] if v['point'] in IDS],'observation mismatch')
    for x in off['checks']:
        for a in ARMS:
            folder=Path(off['root'])/x['point']/a
            proof=read(folder/'audit/isolation.json')
            require(proof['solver']==proof['reviewer'] and proof['solver']['cache_empty'] and
                    proof['solver']['readonly'] and not (folder/'physical.jsonl').exists(),'cache visible')
    return {x['point']:x['observations'] for x in off['checks']}

def smoke(p):
    require(not (B/'runs').exists(),'already started')
    exercise(p,d.mem)
    observations(p)
    actual={key+'/'+a:sha(serial(gate.validation_inputs[(task,a)])) for key,task in IDS.items() for a in ARMS}
    require(actual==p['initial'],'first requests changed')
    save(B/'verified.json',dict(plan=p['id'],at=now(),inputs=actual,solver=5,reviewer=5,calls=0))
    print('All five initial decision hashes match R2. Cache hidden from both executors.',flush=True)

def precheck(p):
    v=read(B/'verified.json')
    require(v['plan']==p['id'] and v['inputs']==p['initial'] and v['calls']==0,'unverified solver')
    for x in p['points']:
        z=read(OLD/'points'/x['id']/'prior.json')
        require(sha(serial(z))==p['zero'][x['id']],'changed zero')
        require(z['score']==0 and z['task']==x['task'] and z['commit']==x['commit'] and
                z['patch_sha256']==x['patch'] and z['tests']['FAIL_TO_PASS'][1]>0,'seed grade changed')
    d.observations=observations(p)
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
    send=gate.client.call
    def guarded(folder,meta,cfg,msg,deadline=None):
        require(meta['arm']=='high' and meta['phase']=='formal' and meta['plan']==p['id']
                and meta['temperature']==(1.3 if meta['role'] in gate.SOLVER else .3),'arm or temperature drift')
        if meta['role'] in gate.SOLVER and meta['step']==0:
            task=meta['task']
            key=next(i for i,name in IDS.items() if name==task)
            require(p['initial'][key+'/'+meta['arm']]==sha(serial(msg)),'first request drift')
        result,r=send(folder,meta,cfg,msg,deadline)
        if r.get('done') and r.get('http')==200 and (r.get('returned')!='deepseek-flash' or r.get('fingerprint')!=FP):
            gate._halt('model-fingerprint-changed',r)
            return None,dict(r,error='model mismatch')
        return result,r
    gate.client.call=guarded
    save(B/'launched.json',dict(at=now(),pid=os.getpid(),plan=p['id'],jobs=50))
    (B/'dispatch.pid').write_text(str(os.getpid())+'\n')
    d.emit(event='sealed',plan=p['id'],jobs=50,pid=os.getpid(),inherited=0)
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
