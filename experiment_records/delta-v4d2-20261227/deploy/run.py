"""One immutable version, one arm. Each shard has its own plan and campaign lock."""
import collections, concurrent.futures as cf, fcntl, os, sys, time, traceback
from pathlib import Path
os.umask(0o077)
B=Path.cwd().resolve()
C=Path(__file__).resolve().parent
sys.path[:0]=[str(B),str(C),str(B.parent)]
from prepare import ROOT, CTRL, ALLOW, COUNTS, sha, serial, require, roster
require(C==CTRL and B in [ROOT/('v4d2-'+k+'-20261227') for k in ('swe0','swe1','tba')],'scope')
import initial_proof
if '-tba-' in B.name:
    import tba_backend as backend
    N,K=4,2
else:
    import swe_backend as backend
    N,K=2,1
from fork_gate import read, save, now, log, redact
import fork_gate as gate

def code():
    return {p.name:sha(p.read_bytes()) for p in C.glob('*.py')}

def offline(plan,pts,one):
    root=B/'offline'/str(time.time_ns())
    backend.setup(plan,True,{})
    with cf.ThreadPoolExecutor(N) as pool:
        def work(p):
            out=root/p['id']
            try:
                r=backend.capture(plan,p,out)
                print('PASS',p['task'],flush=True)
                return r
            except Exception:
                print('FAILED',p['task'],out,flush=True)
                traceback.print_exc()
                raise
        results=list(pool.map(work,pts[:1] if one else pts))
    first=initial_proof.export()
    require(len(first)==len(results),'missing first proof')
    rec=dict(seed_lock=plan["seed_lock"],checks=results,first=first,plan=plan['id'],offline=True,physical=0,at=now(),code=code())
    save(root/'proof.json',rec)
    if not one:
        require(len(pts)==len(results) and not (B/'verified.json').exists(),'proof exists')
        save(B/'verified.json',rec)
    print('OFFLINE',B.name,len(results),sha(serial(rec)),flush=True)

def dispatch(plan,pts):
    shard=B.name.split('-')[1]
    require(plan['allowlist']==ALLOW and plan['jobs']==roster(shard,pts),'allowlist mismatch')
    by_id={p['id']:p for p in pts}
    jobs=collections.deque((by_id[j['point']],j['repeat']) for j in plan['jobs'])
    total=len(jobs)
    require(total==COUNTS[shard] and not gate.held(),'job set changed or held')
    live={}
    bad=[]
    graded=passed=0
    def update(phase):
        save(B/'state.json',dict(plan=plan['id'],at=now(),phase=phase,total=total,waiting=len(jobs),
            workers=N,api_slots=K,running=[(p['task'],n) for p,n in live.values()],
            graded=graded,passed=passed,review=bad,accounted_cny=gate.spent()))
    def work(p,n):
        out=B/'runs'/p['id']/str(n)/'delta_v4'/'attempt-01'
        require(not out.exists() and not gate.held(),'duplicate or hold')
        return backend.execute(plan,p,n,out)
    with (B/'started.json').open('xb') as f:
        f.write(serial(dict(plan=plan['id'],at=now(),pid=os.getpid(),total=total,method=plan['method'],code=code())))
    with cf.ThreadPoolExecutor(N) as pool:
        while live or jobs:
            while jobs and len(live)<N and not gate.held() and not (C/'HOLD').exists():
                p,n=jobs.popleft()
                live[pool.submit(work,p,n)]=(p,n)
            update('running')
            if not live:break
            done,_=cf.wait(live,timeout=8,return_when=cf.FIRST_COMPLETED)
            for fut in done:
                p,n=live.pop(fut)
                row=dict(task=p['task'],point=p['id'],repeat=n,at=now())
                try:
                    result=fut.result()
                    row.update(result)
                    graded+=1
                    passed+=result['score']
                except Exception as exc:
                    bad.append((p['task'],n))
                    row.update(error=redact(str(exc))[:400],stack=[(Path(v.filename).name,v.lineno) for v in traceback.extract_tb(exc.__traceback__)])
                log(B/'events-v4d2.jsonl',row)
                print(row,flush=True)
            if len(bad)>=3 and not graded and not gate.held():gate._halt('startup errors')
    update('complete' if graded==total else 'needs_review')

def main(mode):
    lock=(B/'campaign.lock').open('a')
    fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
    require(not gate.held() and not (C/'HOLD').exists() and not (B/'started.json').exists()
            and not (B/'runs').exists(),'held or already started')
    plan,pts=backend.prepare(N,K)
    print(B.name,plan['id'],len(pts),len(plan['jobs']),'jobs',plan['cfg'],flush=True)
    if mode in ('smoke','offline'):return offline(plan,pts,mode=='smoke')
    require(mode in ('probe','formal'),'unknown mode')
    import transport
    proof=read(B/'verified.json')
    require(proof['plan']==plan['id'] and proof['physical']==0 and proof['offline'] and
            proof['seed_lock']==plan['seed_lock'] and proof['code']==code() and set(proof['first'])=={p['id'] for p in pts} and
            all(r['observations']==plan['observations'][r['point']] for r in proof['checks']),'invalid offline lock')
    transport.install(plan,False)
    route=transport.probe()
    save(B/'connection.json',dict(route=route,at=now(),proof=sha(serial(proof))))
    backend.setup(plan,False,proof)
    print('TRANSPORT VERIFIED',B.name,flush=True)
    if mode=='formal':
        checks=read(C/'approved.json')
        require(checks[B.name]==sha(serial(proof)) and len(checks)==3,'preflight not sealed')
        dispatch(plan,pts)
if __name__=='__main__':main(sys.argv[1])
