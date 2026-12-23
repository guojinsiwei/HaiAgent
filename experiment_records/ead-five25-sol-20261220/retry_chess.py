"""Fresh Delta v4 chess attempt, independent of the running 25-task coordinator."""
import os, fcntl, sys
import resume25 as pool
import cutoff25_v2 as cutoff
import gateway_chess as gateway
from retry400 import resilient_geo
from dispatch25 import *

R=pool.R
F=R/'chess-tls'
PREV='d39d0a106efe9257b7164cd67816e100d610edbe9fc9b5a485c28834ae9a030d'
OLD=pool.new/PREV

def tail():
    rows=[x for x in events(OLD/'physical.jsonl') if x['event']!='start'][-4:]
    assert [x['physical'] for x in rows]==[272,273,274,275]
    assert len({x['body_sha'] for x in rows})==1 and all(x['logical']==271 for x in rows)
    assert [x['posted'] for x in rows]==[True,False,False,True]
    assert rows[0]['error']=='The read operation timed out'
    assert all('UNEXPECTED_EOF_WHILE_READING' in x['error'] for x in rows[1:3])
    assert rows[-1]['http']==200 and rows[-1]['error']=='unexplained output'
    assert rows[-1]['request_id']=='446273f4c350c800226860c0951c2bb0'
    return rows

def setup():
    assert not pool.blocked() and not (F/'launch.json').exists()
    m=read(H/'campaign.json')
    q=pool.prepare(m)
    assert q==read(R/'campaign.json')
    j,=[x for x in q['schedule'] if x['id']==PREV]
    assert j['arm']=='delta_v4' and j['task']=='tb21:chess-best-move' and j['wall']==7200
    assert read(OLD/'job.json')==j and read(OLD/'outcome.json')['status']=='engineering'
    assert not totals(OLD)['pending'] and not (cutoff.D/PREV).exists()
    assert all(j[k]==0 for k in ('prefix_seconds','prefix_tokens','prefix_spent','prefix_requests'))
    assert not (H/'runs'/j['prior']/'audit/official.json').exists()
    tail()
    active=0
    for p in pool.new.glob('*/job.json'):
        x=read(p)
        if x['arm']!=j['arm']:continue
        if x['task']==j['task']:
            assert x==j and not (p.parent/'audit/official.json').exists()
        active+=int(not (p.parent/'outcome.json').exists())
    assert active<q['workers_per_arm']==8
    new=dict(j,id=sha(serial([PREV,F.name,1])),supersedes=PREV,retry_reason=F.name)
    assert not (pool.new/new['id']).exists()
    return m,new

def main():
    F.mkdir(exist_ok=True)
    with (F/'single.lock').open('a') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        m,j=setup()
        route._geo=resilient_geo(route._geo)
        c,proof=route.connect()
        assert c.sock.getpeername()[0]==proof['peer'] and not proof['fallback'] and len(proof['origins'])==2
        c.close()
        assert not pool.blocked()
        print(now(),'CHECKED',j['id'],proof['peer'],flush=True)
        hashes={k:sha((H/k).read_bytes()) for k in ('retry_chess.py','gateway_chess.py','retry400.py','resume25.py','cutoff25_v2.py','deep.py')}
        save(F/'launch.json',dict(job=j,at=now(),pid=os.getpid(),route=proof,hashes=hashes))
        gateway.call=pool.watched_call
        pool.r.gateway=gateway
        pool.trial(m,j)
        st=read(pool.new/j['id']/'outcome.json')
        if st['status']=='engineering':
            cutoff.evaluate,cutoff.host,cutoff.launch=pool.r.evaluate,pool.r.host,pool.r.launch
            cutoff.by_task={v['id']:v for v in pool.r.rows}
            cutoff.envs=pool.r.bench25._cohort()[1]
            cutoff.process(j,m['plan'],'once')
        save(F/'end.json',dict(at=now(),id=j['id'],solver_status=st['status'],cutoff=(cutoff.D/j['id']/'outcome.json').exists()))
if __name__=='__main__':
    if not __debug__ or sys.argv[1:]!=['start']:raise RuntimeError('expected start with assertions')
    main()
