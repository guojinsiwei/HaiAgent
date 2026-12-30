"""One fresh AppWorld attempt only. Keep the failed stream and its unknown cost intact."""
from flow import B,prepare,read,make,verify,require,save,host,gate,route,now,redact,sha
import os,sys,fcntl
def run(mode):
    lock=(B/'controller.lock').open('a')
    fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
    plan,pts=prepare()
    require(mode in ('verify','start') and plan==read(B/'design.json') and
            plan['id']=='10ac10ac5e07ea1bd425e40bf0dcdbf15eed33907722af5faecb97cac588a57b'
            and read(B/'end.json')['engineering']==1 and not gate.held(),'wrong source batch')
    p,c=next((p,c) for p,c in zip(pts,plan['controls']) if p['task']=='b6d1104_1')
    j=make(p,c,plan,False)
    old=B/'runs'/j['id']
    d=B/'recovery-02'/j['id']
    e=host.lines(old/'physical.jsonl')[-1]
    require(not d.exists() and read(old/'job.json')==j and (old/'engineering.json').exists()
            and not (old/'audit/official.json').exists() and not (old/'result.json').exists()
            and e['uid']=='26a800314ab2408981320328cead48e1' and e['unknown'] and not e['done'] and
            e['http']==200 and 'Service temporarily unavailable' in e['error'],'no qualifying outage')
    smoke=make(p,c,plan,True)
    folder=B/read(B/'verified.json')['folder']/smoke['id']
    require(verify(folder,smoke,c,True)==read(folder/'result.json')['identity_sha'],'offline proof')
    require(route._peer is None and route.LONDON_PIN==plan['peer'],'wrong peer')
    route._peer=plan['peer']
    con,rt=route.connect('/v1/chat/completions')
    try:
        require(rt['peer']==con.sock.getpeername()[0]==plan['peer'] and not rt['fallback'] and
                len(rt['origins'])==2 and all(x['ip']==rt['peer'] and x['country']=='GB' and x['city']=='London'
                                             for x in rt['origins']),'unknown ingress')
    finally:con.close()
    print(now(),mode,p['task'],p['cut'],rt['peer'],rt['fallback'],flush=True)
    if mode=='verify':return
    require(not gate.held(),'hold')
    d.mkdir(mode=0o700,parents=True,exist_ok=False)
    j=dict(j,attempt=2)
    save(d/'job.json',j)
    save(d/'recovery.json',dict(failed_uid=e['uid'],unknown=True,pid=os.getpid(),at=now(),route=rt,
                reason='upstream stream interruption',previous=sha((old/'physical.jsonl').read_bytes())))
    try:
        r=host.run(d,p,j,None)
        proof=verify(d,j,c,False)
        save(d/'result.json',dict(r,method=plan['method'],identity_sha=proof))
        print('END',r['score'],r['tokens'])
    except Exception as exc:
        save(d/'engineering.json',dict(at=now(),error=redact(str(exc)),kind=type(exc).__name__))
        print('ERROR',redact(str(exc)))
        sys.exit(1)
if __name__=='__main__':
    os.umask(0o077)
    run(sys.argv[1])
