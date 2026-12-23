"""Single fresh run for the confirmed Delta v4 SWE-Pro 400. Never mutate a live worker."""
import resume25 as pool
import gateway400 as fixed
import cutoff25_v2 as cutoff
from dispatch25 import *
import os,fcntl,sys,ssl
from http.client import RemoteDisconnected
R=pool.R
PREV='f5cde88c005b3036074f0d7e12d97fcc9bbd04b2d679d5f8f630d4422a5565f6'
OLD=R/'runs'/PREV
F=R/'http400'
def resilient_geo(fetch):
    def get(host,path):
        for i in range(4):
            try:return fetch(host,path)
            except (ssl.SSLEOFError,TimeoutError,ConnectionResetError,RemoteDisconnected) as exc:
                print(now(),'GEO_RETRY',host,type(exc).__name__,i+1,flush=True)
                if i==3:raise
                time.sleep(i+1)
    return get
def setup():
    assert __debug__ and not pool.blocked()
    m=read(H/'campaign.json')
    q=pool.prepare(m)
    assert read(R/'campaign.json')==q
    j,=[x for x in q['schedule'] if x['id']==PREV]
    assert j['arm']=='delta_v4' and j['task'].startswith('swepro:instance_qutebrowser__qutebrowser-70248f')
    assert j['wall']==3000 and j==read(OLD/'job.json')
    assert read(OLD/'outcome.json')['status']=='engineering' and totals(OLD)['pending']==0
    assert not (OLD/'audit/official.json').exists() and not (cutoff.D/PREV).exists()
    last=events(OLD/'physical.jsonl')[-1]
    assert last['physical']==17 and last['request_id']=='7b699235b005851e18a4527ae3edf314' and fixed.retry_generic_400(last)
    for k in ['prefix_seconds','prefix_tokens','prefix_spent','prefix_requests']:assert j[k]==0
    active=[x for x in q['schedule'] if x['arm']==j['arm'] and not (pool.new/x['id']/'outcome.json').exists()]
    assert len(active)<q['workers_per_arm']==8
    retry=dict(j,id=sha(serial([PREV,'http400',1])),supersedes=PREV,retry_reason='http400')
    assert not (pool.new/retry['id']).exists()
    return m,retry

def main(mode):
    F.mkdir(exist_ok=True)
    with (F/'single.lock').open('a') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        m,j=setup()
        route._geo=resilient_geo(route._geo)
        c,proof=route.connect()
        assert c.sock.getpeername()[0]==proof['peer'] and not proof['fallback'] and len(proof['origins'])==2
        c.close()
        print(now(),'CHECKED',j['id'],proof['peer'],j['cfg'],j['wall'],flush=True)
        if mode=='check':return
        assert mode=='start' and not (F/'launch.json').exists()
        save(F/'launch.json',dict(job=j,at=now(),pid=os.getpid(),route=proof,
            hashes={k:sha((H/k).read_bytes()) for k in ('gateway400.py','retry400.py','resume25.py','cutoff25_v2.py')}))
        fixed.call=pool.watched_call
        pool.r.gateway=fixed
        pool.trial(m,j)
        st=read(pool.new/j['id']/'outcome.json')
        if st['status']=='engineering':
            cutoff.evaluate,cutoff.host,cutoff.launch=pool.r.evaluate,pool.r.host,pool.r.launch
            cutoff.by_task={v['id']:v for v in pool.r.rows}
            cutoff.envs=pool.r.bench25._cohort()[1]
            cutoff.process(j,m['plan'],'once')
        save(F/'end.json',dict(at=now(),id=j['id'],solver_status=st['status'],cutoff=(cutoff.D/j['id']/'outcome.json').exists()))
if __name__=='__main__':
    if not __debug__:raise RuntimeError('assertions required')
    main(sys.argv[1])
