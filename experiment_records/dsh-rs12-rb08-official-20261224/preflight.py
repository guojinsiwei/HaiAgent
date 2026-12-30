"""Offline native DSH two-arm check in the actual frozen SWE workspaces."""
import concurrent.futures as cf,os,sys,time,traceback
from pinned import B, OLD, ARMS, locks,prepare,sha,serial,read,save,now,require
import host
import fork_gate as gate
import limit200
limit200.install()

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
            r=host.run(d,p,j,mem[p['task']] if a=='rb' else None,gate.gate)
            require(r['offline'] and r['patch_sha']==p['patch'] and r['tools']>=1 and not (d/'physical.jsonl').exists(),'invalid smoke')
            i=read(d/'audit/device/identity.json')
            require(i['solverTemperature']==plan['temperature'][a] and i['samples']==1,'wrong temperature')
            require((i.get('source')==plan['v4'])==(a=='delta_v4') and (i.get('memory') is not None)==(a=='rb'),'arm mismatch')
            if a=='delta_v4':
                require(all(i['config'][k] for k in ('semanticPlannerEnabled','criticEnabled','monitorEnabled','explorationEnabled')),'v4 roles disabled')
            req=[e for e in host.lines(d/'audit/host-ledger.jsonl') if e['event']=='request']
            require(any(e['role'] in gate.SOLVER for e in req) and all(e['temperature']==(plan['temperature'][a]
                    if e['role'] in gate.SOLVER else plan['auxiliary_temperature']) for e in req),'request temperature')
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
