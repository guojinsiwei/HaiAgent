"""One locked transfer of unused experimental slots to later, verified failure points."""
from pathlib import Path
import os,time,sys,fcntl,json,collections
import dispatch as ds,bank_tb,route,fork_gate,host
from infra_tb import now,save,read,serial,sha,log
from fork_gate import require
B=ds.B
OLD=ds.PREVIOUS
REC=OLD/'recovery-v1'
X=REC/'transfer'
def locks_ok():
    require(not fork_gate.held() and not (B/'DRAIN-NEW').exists(),'stop requested')
    require(all(not (OLD/p).exists() for p in ('HOLD','STOP','USER-STOP','DRAIN','PAID_START_HOLD')),'previous campaign held')
    require((X/'drain').is_file() and (REC/'follow/drain').is_file() and
            not (REC/'follow/start.json').exists(),'prior dispatch still admitting')
    require(len(list((OLD/'runs').glob('*/job.json')))==26 and 26+45<=75,'new allocation exceeds unused slots')
def pending():
    # The old dispatch has closed all admissions. Each live slot could occupy one model connection.
    rows=host.lines(X/'progress.jsonl')
    issued=read(X/'start.json')['assignments']
    require(len(issued)==67 and sum(r['outcome']=='deferred' for r in rows)==52,'old queue not drained')
    return len(issued)-len(rows)
def verify_peer():
    con,rt=route.connect('/v1/chat/completions')
    try:
        require(con.sock.getpeername()[0]==rt['peer']=='offline-peer-10.invalid' and not rt['fallback']
                and len(rt['origins'])==2 and all(x['country']=='GB' and x['city']=='London' and
                x['ip']==rt['peer'] for x in rt['origins']),'unverified route')
    finally:con.close()
    return rt
def base():
    locks_ok()
    require(B==Path.cwd()==Path('/EXAMPLE_WORKSPACE/motivation-classics-20261220/hard-fork-relay-20261224'),'scope')
    require(not (B/'runs').exists() and not (B/'launched.json').exists(),'duplicate run')
    check=read(B/'restoration.json')
    pts=read(B/'targets.json')
    require(check['targets']==sha(serial(pts)) and pts==ds.points_mix.build(),'point drift')
    for name,h in check['files'].items():require(sha((B/name).read_bytes())==h,'staged file changed: '+name)
    pre=B/check['group']
    require(check['zero']==5 and len(list(pre.glob('*/audit/official.json')))==5 and
      all(read(p)['score']==0 for p in pre.glob('*/audit/official.json')) and not list(pre.glob('*/physical.jsonl')),'nonzero checkpoint')
    pairs=bank_tb.retrieve(pts)
    inputs={row['task']:bank_tb.messages(row) for row,score in pairs.values()}
    require(set(inputs)=={'schemelike-metacircular-eval','cs61_fa24_hw08','polyglot-c-py','f323bae_2'},'retrieval pool')
    return pairs,inputs
def mark(state,**kw):
    r=dict(stage=state,time=now(),pid=os.getpid(),**kw)
    save(B/'stage.json',r);log(B/'events.jsonl',r);print(r,flush=True)
def main():
    pairs,inputs=base()
    if sys.argv[1:] == ['check']:
        print('dry',pending(),sorted(inputs),verify_peer()['peer']);return
    require(sys.argv[1:]==['start'],'check/start')
    mark('waiting_for_induction_slot',remaining=pending())
    while pending()>3:
        locks_ok();time.sleep(15)
    locks_ok()
    mark('memory',remaining=pending())
    save(B/'tls.json',verify_peer())
    # Two fixed sources are reused byte for byte, two are newly induced. No answers from a target enter memory.
    bank_tb.build(pairs,inputs)
    locks_ok()
    mark('offline_15')
    sys.argv=['dispatch.py','offline']
    ds.main()
    plan,pts,mem=ds.prepare()
    frozen=read(B/'verified.json')
    require(frozen['plan']==plan['id'] and frozen['smoke']==15,'validation incomplete')
    require(not list((B/frozen['folder']).glob('*/physical.jsonl')),'offline invocation')
    mark('waiting_for_old_workers',remaining=pending(),plan=plan['id'])
    while not (X/'end.json').exists():
        locks_ok();time.sleep(12)
    with (OLD/'queue.lock').open('a') as a,(OLD/'campaign.lock').open('a') as b:
        for f in (a,b):fcntl.flock(f,fcntl.LOCK_EX)
        locks_ok()
        require(pending()==0 and read(X/'end.json')['plan']==read(OLD/'design.json')['id'],'old workers')
        require(plan==ds.prepare()[0] and not (B/'runs').exists(),'post-check drift')
        save(B/'launched.json',dict(id=plan['id'],at=now(),pid=os.getpid(),route=verify_peer(),
            prior_logical=26,planned=45,conditions=plan['temperature']))
        mark('running',plan=plan['id'])
        sys.argv=['dispatch.py','run']
        ds.main()
        mark('complete',**read(B/'end.json'))
if __name__=='__main__':
    os.umask(0o077)
    with (B/'queue.lock').open('a') as lk:
        fcntl.flock(lk,fcntl.LOCK_EX|fcntl.LOCK_NB)
        main()
