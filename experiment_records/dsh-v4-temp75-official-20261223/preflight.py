"""Offline native DSH four-temperature check in the actual frozen SWE workspaces."""
import concurrent.futures as cf,os,sys,time,traceback
from pinned import B, OLD, ARMS, locks,prepare,sha,serial,read,save,now,require
import host
import fork_gate as gate
import limit75
limit75.install()

def job(plan,j,phase,attempt):
    pid,rep,arm=j
    id=sha(serial([plan['id'],phase,j,attempt]))
    return dict(id=id,experiment=plan['id'],repeat=rep,arm=arm,phase=phase,cfg=plan['cfg'])

def exercise(plan,mem,one=False):
    base=B/'offline'/plan['id']/str(time.time_ns())
    def test(p):
        hashes=set()
        for a in ARMS:
            d=base/p['id']/a
            j=job(plan,[p['id'],0,a],'smoke',1)
            r=host.run(d,p,j,None,gate.gate)
            require(r['offline'] and r['patch_sha']==p['patch'] and r['tools']>=1 and not (d/'physical.jsonl').exists(),'invalid smoke')
            hashes.add(r['observations'])
            print(now(),p['task'],a,'passed',r['tools'],flush=True)
        require(len(hashes)==1,'different observations')
        return dict(task=p['task'],point=p['id'],observations=hashes.pop(),arms=list(ARMS))
    with cf.ThreadPoolExecutor(max_workers=4) as pool:
        checks=list(pool.map(test,plan['points'][:1] if one else plan['points']))
    if not one:
        save(B/'offline-check.json',dict(verified=plan['id'],at=now(),checks=checks,paid=0,root=str(base)))
    print(now(),'verified',len(checks)*len(ARMS),flush=True)

if __name__=='__main__':
    handles=locks()
    design,mem=prepare()
    gate.initialize(design)
    exercise(design,mem,sys.argv[1:]==['--one'])
