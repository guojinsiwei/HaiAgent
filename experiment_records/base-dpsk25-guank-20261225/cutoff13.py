"""Grade the stopped submissions only. No solver or model transport."""
from pathlib import Path as P
from concurrent.futures import ThreadPoolExecutor
import os, sys, fcntl, traceback

os.umask(0o077)
D=P(__file__).resolve().parent
A=D.parent
O=A.parent/'ead-v4-dsh-deepseek-25-20261220'
sys.path.insert(0,str(O))
import cutoff25_v2 as c
from cutoff25_v2 import read,save,sha,serial,now,require,totals
class CapFolder:
    # The base job folder uses the first 20 hex digits, the ledger has the full ID.
    def __init__(self,p,j):
        self.root=p
        self.name=j['id']
    def __truediv__(self,k):
        return self.root/k

def digest(p):
    return sha(p.read_bytes())

def source_hashes(p):
    return {f:digest(p/f)for f in ('job.json','meter.json','error.txt','physical.jsonl','audit/host-ledger.jsonl',
        'audit/identity.json','audit/isolation.json','audit/dsh.jsonl','audit/provider-stop.json')}

def eligible(p):
    a=p/'audit'
    if (a/'official.json').exists() or (p/'outcome.json').exists() or not (p/'meter.json').exists():return
    if read(p/'meter.json')['physical']!=400:return
    j=read(p/'job.json')
    t=j['task'];r=rows[t]
    i=read(a/'identity.json');iso=read(a/'isolation.json')
    require(j['arm']==i['arm']=='base' and i['task']==t and j['phase']=='official' and j['experiment']==i['experiment']==plan['experiment'],'assignment')
    require(j['id']==sha(serial([j['experiment'],t,'official'])) and j['id'][:20]==p.name,'id')
    require(i['profile']==plan['profile'] and i['worker']==plan['pins']['worker.mjs'] and j['cfg']==plan['cfg'],'worker')
    require(iso['verified'] and iso['image']==r['image_id'] and j['workspace']==r['workdir'],'image')
    reason=read(a/'provider-stop.json')['reason']
    err=(p/'error.txt').read_text().strip().splitlines()[-1]
    require(err=='RuntimeError: provider or time limit stop','stop')
    proof=c.request_cap(CapFolder(p,j),400,reason,err)
    m=totals(p)
    require(proof and m['requests']==400 and m['complete']>0 and not m['pending'],'limit proof')
    return (p,j,dict(m,cap_proof=proof,stop=reason,original_error=err),source_hashes(p))

def grade(entry):
    p,j,meta,hashes=entry
    t=j['task'];r=rows[t];out=D/j['id'];a=out/'audit';s=out/'scratch'
    if out.exists():return
    require(not (p/'audit/official.json').exists() and not (p/'outcome.json').exists(),'protected grade')
    if any((d/f).exists()for d in (D,A)for f in ('STOP','HOLD','USER-STOP')):return
    out.mkdir()
    try:
        a.mkdir()
        save(out/'source.json',dict(origin=str(p),job=j,started=now(),metadata=meta,hashes=hashes,script=digest(P(__file__))))
        print(now(),'GRADING',t,flush=True)
        def restore(spec):
            require(spec['image']==r['image_id'] and spec['workspace']==r['workdir'],'image mismatch')
            work=s/'work'
            require(work.is_dir() and not work.is_symlink(),'starter')
            if j['benchmark'] in ('swepro','sweverified'):
                require(read(a/'checkout.json')==read(p/'audit/checkout.json'),'checkout')
            work.rename(out/'starter')
            original=c.copy_tree(p/'scratch/work',work)
            save(out/'snapshot.json',dict(work=original,image=spec['image'],workspace=spec['workspace'],solver_calls=0))
            return True
        env=c.app_grade(j,r,p,out) if j['benchmark']=='appworld' else evaluate(j,a,s,restore)
        g=read(a/'official.json')
        require(env==c.envs[t] and g['id']==t and g['score'] in (0,1),'grade')
        require(not (p/'audit/official.json').exists() and hashes==source_hashes(p) and not (out/'physical.jsonl').exists(),'source changed')
        save(out/'outcome.json',dict(meta,id=j['id'],arm='base',task=t,experiment=j['experiment'],status='scored',environment=env,score=g['score'],cutoff='requests',scored_at=now(),additional_requests=0))
        print(now(),'SCORED',t,g['score'],flush=True)
    except Exception:
        err=traceback.format_exc()
        save(out/'error.json',dict(time=now(),detail=err[-2800:]))
        print(now(),'FAULT',t,err[-650:],flush=True)

if __name__=='__main__':
    lock=(D/'grade.lock').open('a');fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
    raw=(A/'run.lock').open('rb');fcntl.flock(raw,fcntl.LOCK_SH|fcntl.LOCK_NB)
    plan=read(A/'campaign.json');old=read(O/'campaign.json')['plan']
    require(plan['profile']['maxRequests']==400 and all(digest(A/k)==v for k,v in plan['pins'].items()),'plan')
    require(all(digest(P(k))==v for k,v in old['files'].items()),'historical pins')
    catalog,evaluate,c.host,c.launch=c.bench25.prepare_bench()
    os.chdir(c.launch.ROOT)
    require(catalog==plan['rows']==old['rows'],'catalog')
    rows={r['id']:r for r in catalog};c.envs=c.bench25._cohort()[1]
    work=[x for p in sorted(A.glob('runs/*')) if (x:=eligible(p))]
    require(len(work)==len({x[1]['task']for x in work})==13,'scope')
    if not (D/'plan.json').exists():
        save(D/'plan.json',dict(started=now(),jobs=[x[1]['id'] for x in work],input_sha=digest(A/'campaign.json'),scorer_sha=digest(O/'cutoff25_v2.py'),model_requests=0))
    require(read(D/'plan.json')['jobs']==[x[1]['id'] for x in work],'plan drift')
    print(now(),'READY',len(work),flush=True)
    with ThreadPoolExecutor(5) as pool:list(pool.map(grade,work))
    scored=[read(f)for f in D.glob('*/outcome.json')]
    result=dict(finished=now(),scored=len(scored),passed=sum(x['score']for x in scored),faults=len(list(D.glob('*/error.json'))),additional_requests=0)
    save(D/'end.json',result);print(result,flush=True)
