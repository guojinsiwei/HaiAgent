"""Generate plan trees only from the public inputs, without task feedback."""
import sys,os,uuid,fcntl,traceback,threading,time,concurrent.futures as cf
from pathlib import Path
os.umask(0o077)
B=Path.cwd()
sys.path.insert(0,str(B))
assert B.name in ('eager-tba-20261227','eager-swe0-20261227','eager-swe1-20261227')
import fork_gate as gate
from fork_gate import require,read,save,log,sha,serial,now,redact
import eager_core as core
import eager_transport as client
from collections import defaultdict
N=8 if 'tba' in B.name else 4
M=5 if N==8 else 10
D=B/'planning'
def group(pt):
    return pt['benchmark'] if N==8 else 'swe'
def planload():
    plan=read(B/'backend-plan.json')
    check=read(B/'captured.json')
    require(check['plan']==plan['id']==sha(serial({k:v for k,v in plan.items() if k!='id'})),'plan mismatch')
    require(all(sha((B/p).read_bytes())==v for p,v in plan['files'].items()),'asset mismatch')
    require(all(check['inputs'][p['id']]==plan['inputs'][p['id']+'/high'] for p in plan['points']),'input ledger drift')
    return plan
def main():
    fd=(B/'planning.lock').open('a')
    fcntl.flock(fd,fcntl.LOCK_EX|fcntl.LOCK_NB)
    plan=planload()
    gate._pool=threading.BoundedSemaphore(N)
    gate._plan=plan
    client.install()
    config=dict(id=plan['id'],method='EAGer-adapt on DSH first-plan text',M=M,temperature=core.T,K=core.TOPK,
              threshold=core.THETA,max_tokens=core.MAXTOK,workers=N,api_slots=N,
              files={k:sha((Path(__file__).parent/k).read_bytes()) for k in ['seed.py','eager_core.py','eager_transport.py']})
    if (D/'frozen.json').exists():require(config==read(D/'frozen.json'),'different algorithm')
    else:save(D/'frozen.json',config)
    def work(pt,budget,phase):
        d=D/pt['id']/phase
        if (d/'tree.json').is_file():
            tree=read(d/'tree.json')
            require(tree['limit']==budget,'budget drift')
            return len(tree['leaves'])
        d.mkdir(parents=True,exist_ok=False)
        try:
            msg=read(B/'offline'/pt['id']/'input.json')
            generate=client.planner(d,plan,pt,msg,phase)
            tree=core.generate(generate,budget)
            save(d/'tree.json',tree)
            result=dict(task=pt['task'],point=pt['id'],phase=phase,count=len(tree['leaves']),peak=tree['peak'],
                     scanned=tree['measured'],at=now(),tree_sha=sha(serial(tree)))
            log(D/'events.jsonl',result);print(result,flush=True)
            return result['count']
        except Exception as e:
            error=dict(at=now(),task=pt['task'],error=redact(str(e)),stack=[(Path(f.filename).name,f.lineno) for f in traceback.extract_tb(e.__traceback__)])
            save(d/'error.json',error);print(error,flush=True);raise
    with cf.ThreadPoolExecutor(N) as pool:
        fs=[(p,pool.submit(work,p,M,'initial')) for p in plan['points']]
        counts=defaultdict(dict)
        for p,f in fs:counts[group(p)][p['id']]=f.result()
        save(D/'counts.json',counts)
        if N==4:
            peer=B.parent/('eager-swe'+('1' if 'swe0' in B.name else '0')+'-20261227')/'planning'/'counts.json'
            for _ in range(900):
                require(not gate.held(),'hold')
                if peer.is_file():break
                time.sleep(2)
            counts['swe'].update(read(peer)['swe'])
            require(len(counts['swe'])==10,'incomplete SWE')
        extra={}
        for subset in counts.values():extra.update(core.allocate(subset,M))
        save(D/'allocation.json',dict(counts=counts,extra=extra))
        fs=[pool.submit(work,p,extra[p['id']],'adapt') for p in plan['points'] if p['id'] in extra]
        for f in fs:f.result()
    save(D/'complete.json',dict(at=now(),plan=plan['id'],status='ready'))
if __name__=='__main__':main()
