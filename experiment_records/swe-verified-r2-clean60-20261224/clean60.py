"""Replay two frozen SWE-Verified points with the R2 launch and recovery protocols."""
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
IDS={'bf87eea54538e74b':'pydata__xarray-4687','d228b05352511a21':'pydata__xarray-6599'}
def prepare():
    require(B==Path.cwd()==ROOT/'swe-verified-r2-clean60-20261224' and not gate.held(),'wrong run or on hold')
    require_mini_off()
    p=read(P/'design.json')
    require(p.pop('id')==ORIG==sha(serial(p))==read(B/'parent.json')['id']
            and read(P/'state.json')['phase']=='complete','parent identity')
    require(p['temperature']==dict(delta_v4=1.2,high=1.6,rb=1.2) and p['auxiliary_temperature']==.3
            and p['cfg']==dict(group='DeepSeek official',model='deepseek-flash',account_reasoning=False)
            and p['arms']==list(ARMS) and not p['inherited'] and p['v4']==host.V4
            and (p['workers'],p['api_slots'],p['turns'],p['maxRequests'],p['maxTools'],p['seconds'],
                 p['samples'],p['repeats'],p['max_tokens'])==(8,4,200,400,600,7200,1,10,16384),'historic profile drift')
    for name,h in p['sources'].items():
        require(sha((ROOT/name).read_bytes())==h,'parent drift '+name)
        if Path(name).parent==Path(P.name):
            require(sha((B/Path(name).name).read_bytes())==h,'copied source drift '+name)
    for name,h in p['external'].items():require(sha(Path(name).read_bytes())==h,'external drift')
    for name in ('managed.py','decision_feedback.py','test_feedback.py'):
        require(sha((B/'maintenance'/name).read_bytes())==read(P/'maintenance/manifest.json')[name],'repair code drift')
    mem=bank.memories(bank.mkplan())
    require(sha(bank.SEAL.read_bytes())==p['memory_lock'],'memory changed')
    pts=[x for x in p['points'] if x['id'] in IDS]
    require({v['id']:v['task'] for v in pts}==IDS,'points')
    inputs={}
    for x in pts:
        key=x['id']
        folder=OLD/'points'/key
        require(x['origin']['score']==x['pre_score']==0 and x['cut']==(30 if key.startswith('bf87') else 21),'bad cut')
        data=mem[x['task']].encode()
        require(sha(data)==p['memory'][x['task']]['sha'] and p['memory'][x['task']]['source']!=x['task'],'memory drift')
        for f,k in [('tmp.tar','tmp'),('base.diff','patch'),('prefix.json','prefix_hash')]:
            blob=(folder/f).read_bytes()
            require(sha(blob)==x[k] and all(w not in blob and w not in data for w in
                    (b'/opt/miniconda3/pkgs',b'xarray-2025',b'site-packages/xarray')),'seed contamination')
        for arm in ARMS:
            log=P/'validation'/key/arm/'physical.jsonl'
            require(sha(log.read_bytes())==read(P/'validation.json')['hashes'][str(log.relative_to(P))],'validation drift')
            last=host.lines(log)[-1]
            require(last['event']=='ok' and last['endpoint']==gate.client.route.ENDPOINT and
                last['returned']==last['requested']=='deepseek-flash' and last['fingerprint']==FP
                and last['temperature']==p['temperature'][arm],'prior profile')
            inputs[key+'/'+arm]=last['initial_sha']
    queue=[j for j in p['jobs'] if j[0] in IDS]
    require(len(queue)==60 and {tuple(j) for j in queue}=={(k,n,a) for k in IDS for n in range(10) for a in ARMS},'bad roster')
    p.update(experiment=B.name,parent=ORIG,points=pts,jobs=queue,cohorts={k:[v for v in values if v in IDS] for k,values in p['cohorts'].items()},
        memory={v['task']:p['memory'][v['task']] for v in pts},initial=inputs,
        validation='Frozen R2 first-request hashes and official source rollouts. Six offline DSH checks and two native zero grades.',
        change='Read-only empty Conda cache for solve and public review. Apply R2 feedback to confirmed format interruptions only.',
        fingerprint_reference=FP,local_files={str(f.relative_to(B)):sha(f.read_bytes()) for f in sorted([*B.glob('*.py'),*B.glob('*.mjs'),B/'route.yml',*(B/'maintenance').glob('*.py')])})
    p['id']=sha(serial(p))
    if (B/'design.json').exists():require(read(B/'design.json')==p,'changed configuration')
    else:save(B/'design.json',p)
    return p,mem

def observations(p):
    off=read(B/'offline-check.json')
    require(off['verified']==p['id'] and not off['paid'] and off['checks']==[
        v for v in read(P/'offline-check.json')['checks'] if v['point'] in IDS],'observation mismatch')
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
    save(B/'verified.json',dict(plan=p['id'],at=now(),inputs=actual,solver=6,reviewer=6,calls=0))
    print('All six initial decision hashes match R2. Cache hidden from both executors.',flush=True)

def precheck(p):
    v=read(B/'verified.json')
    require(v['plan']==p['id'] and v['inputs']==p['initial'] and v['calls']==0,'unverified solver')
    for x in p['points']:
        z=read(B/'zero'/x['id']/'verified.json')
        require(z['score']==0 and z['task']==x['task'] and z['commit']==x['commit'] and
                z['patch_sha256']==x['patch'] and z['tests']['FAIL_TO_PASS'][1]>0,'seed grade changed')
    d.observations=observations(p)
    con,rt=gate.client.route.connect()
    try:
        require(con.sock.getpeername()[0]==rt['peer']=='offline-peer-8.invalid' and rt['host']=='api.deepseek.com'
                and not rt['fallback'] and len(rt['origins'])==2 and gate.client.token(p['cfg']['group']),'provider')
    finally:con.close()
    save(B/'transport.json',dict(at=now(),proof=rt,plan=p['id']))

def launch(p):
    require(not (B/'runs').exists() and not (B/'launched.json').exists() and not gate.held(),'duplicate')
    precheck(p)
    # Fail before executing any mismatched decision. Persist the actual provider response metadata.
    send=gate.client.call
    def guarded(folder,meta,cfg,msg,deadline=None):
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
    save(B/'launched.json',dict(at=now(),pid=os.getpid(),plan=p['id'],jobs=60))
    (B/'dispatch.pid').write_text(str(os.getpid())+'\n')
    d.emit(event='sealed',plan=p['id'],jobs=60,pid=os.getpid(),inherited=0)
    phase=d.dispatch()
    if phase=='needs_review' and not gate.held():
        # Use the same bounded post-run repair as R2, after every active worker has exited.
        repair.PLAN=p['id']
        allowed,quarantine=repair.candidates()
        repair.retry=allowed
        save(B/'handoff.json',dict(plan=p['id'],retry=list(allowed.values()),quarantine=quarantine,at=now()))
        if allowed:
            prior={path:sha(path.read_bytes()) for path in (B/'runs').glob('*/*/*/attempt-*/official.json')}
            d.inspect=repair.inspect
            repair.feedback.install()
            phase=d.dispatch()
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
