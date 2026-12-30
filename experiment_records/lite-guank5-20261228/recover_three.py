"""Fresh Lite continuations only for the three ungraded attempts in this pilot."""
from concurrent.futures import ThreadPoolExecutor
from lite import B, prepare, read, make, verify, require, save, host, gate, route, now, redact, sha
import os, sys, fcntl
PLAN='5463d9479b1a063e244736322b18d3012b2dd37ab2064c6a33883c3ab08b918f'
EXPECTED={
    'circuit-fibsqrt':('50463f31c1d24a0a988d5a2e46ad6f21','semantic_planner',400,165),
    'cs61_fa24_hog':('4639dfdeb9d94847bead348359064a9c','critic',400,45),
    'b6d1104_1':('000c88f161024e1c8994e6f972b989f6','solver',200,136),
}
DONE={'cancel-async-tasks':0,'large-scale-text-editing':1}
OUT=B/'recovery-02'

def selection():
    plan,pts=prepare()
    require(plan['id']==PLAN and read(B/'design.json')==plan and read(B/'end.json')['plan']==PLAN
            and read(B/'end.json')['engineering']==3 and read(B/'end.json')['graded']==2,'batch changed')
    require(not gate.held() and not any(B.glob('recovery-*')),'already attempted or held')
    require({p['task'] for p in pts}==set(EXPECTED)|set(DONE),'wrong task set')
    queue=[]
    for p,c in zip(pts,plan['controls']):
        t=p['task']
        j=make(p,c,plan,False)
        old=B/'runs'/j['id']
        require(read(old/'job.json')==j and j['attempt']==1,'attempt identity')
        if t in DONE:
            require(read(old/'result.json')['score']==read(old/'audit/official.json')['score']==DONE[t],'graded control')
            continue
        require((old/'engineering.json').exists() and not (old/'result.json').exists() and
            not (old/'audit/official.json').exists() and read(old/'meter.json')['failed'],'no eligible failure')
        rows=host.lines(old/'physical.jsonl')
        x=rows[-1]
        require(x['event']=='error' and x['posted'] and x['unknown'] and not x.get('done')
                and (x['uid'],x['role'],x['http'],x['step'])==EXPECTED[t] and
                sum(bool(z.get('unknown')) for z in rows)==1,'failure identity')
        if x['http']==400:
            require(not x.get('frames') and x['error'].startswith('HTTP 400 Invalid request'),'unexpected response')
        else:
            require(x.get('frames')==2884 and 'stream was interrupted' in x['error'],'unexpected stream')
        sj=make(p,c,plan,True)
        smoke=B/read(B/'verified.json')['folder']/sj['id']
        require(read(smoke/'job.json')==sj and verify(smoke,sj,c,True)==read(smoke/'result.json')['identity_sha'],
                'offline proof')
        require(all(j[k]==0 for k in ('prefix_requests','prefix_seconds','prefix_tokens','prefix_spent')) and
                j['wall']==7200 and j['seedJob']==read(old/'job.json')['seedJob'],'limits or seed')
        record=dict(failed_uid=x['uid'],request_id=x['request_id'],role=x['role'],http=x['http'],
                    old_ledger=sha((old/'physical.jsonl').read_bytes()),old_tokens=read(old/'meter.json')['tokens'],
                    old_charge_unresolved=True,cut=p['cut'],old_attempt=1,fresh_attempt=2)
        queue.append((p,c,dict(j,attempt=2),record))
    require(len(queue)==3,'wrong size')
    return plan,queue

def one(item):
    p,c,j,rec=item
    require(not gate.held() and j['task'] in EXPECTED,'held')
    d=OUT/j['id']
    d.mkdir(mode=0o700,exist_ok=False)
    save(d/'job.json',j)
    save(d/'recovery.json',dict(rec,started=now()))
    print(now(),'START',p['task'],p['cut'],j['solver_temperature'],flush=True)
    try:
        result=host.run(d,p,j,None)
        stamp=verify(d,j,c,False)
        save(d/'result.json',dict(result,method=j['method'],identity_sha=stamp))
        print(now(),'END',p['task'],result['score'],result['tokens'],flush=True)
        return result['score']
    except Exception as exc:
        save(d/'engineering.json',dict(at=now(),kind=type(exc).__name__,error=redact(str(exc))))
        print(now(),'ERROR',p['task'],redact(str(exc)),flush=True)
        return None

def main(mode):
    require(mode in ('check','start'),'usage check or start')
    lock=(B/'controller.lock').open('a')
    fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
    plan,queue=selection()
    require(route._peer is None and route.LONDON_PIN==plan['peer'],'route pin mismatch')
    route._peer=plan['peer']
    con,rt=route.connect('/v1/chat/completions')
    try:
        require(rt['peer']==con.sock.getpeername()[0]==plan['peer'] and not rt['fallback'] and
            len(rt['origins'])==2 and all(s['ip']==rt['peer'] and s['country']=='GB' and s['city']=='London'
            for s in rt['origins']),'unverified route')
    finally:con.close()
    print(now(),mode,[(p['task'],p['cut'],j['solver_temperature'])for p,c,j,rec in queue],rt['peer'],flush=True)
    if mode=='check':return
    require(not gate.held(),'held')
    OUT.mkdir(mode=0o700,exist_ok=False)
    save(OUT/'start.json',dict(at=now(),plan=PLAN,pid=os.getpid(),route=rt,tasks=sorted(EXPECTED),
            controller=sha((B/'recover_three.py').read_bytes())))
    with ThreadPoolExecutor(max_workers=3) as pool:
        results=list(pool.map(one,queue))
    save(OUT/'end.json',dict(at=now(),plan=PLAN,graded=3-results.count(None),passed=results.count(1),
            engineering=results.count(None)))
if __name__=='__main__':
    os.umask(0o077)
    main(sys.argv[1])
