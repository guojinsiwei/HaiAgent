"""One follow-up per terminal transport interruption, never re-score a graded run."""
import sys, os, time, fcntl
from datetime import datetime
from concurrent.futures import ThreadPoolExecutor,as_completed
from collections import Counter
from pathlib import Path
import evidence,transfer,cold_gate,progress
from driver import B,R,PLAN,read,save,log,sha,now,host,dispatch,g,verify,require
S=R/'transfer'
F=R/'follow'
def transport(r):
    if evidence.empty400(r):return 'generic_rejection'
    if r.get('event')!='error' or not r.get('posted') or not r.get('unknown') or not r.get('reserve') or r.get('reserve')!=r.get('charge'):return None
    if any(r.get(k) for k in ('toolnames','reply_sha','first_content_s','usage','tokens','returned','completion_id','done','finish_reason')):return None
    if r.get('http')==200 and r.get('request_id') and r.get('error','').startswith('provider: Service temporarily unavailable, please retry shortly'):
        return 'service_unavailable'
    if r.get('http') is None and not r.get('request_id') and r.get('logical',0)>1 and r.get('error')=='Remote end closed connection without response':
        return 'no_response_mid_run'
    return None
def classify(j,d):
    err=read(d/'engineering.json')['error'];meter=read(d/'meter.json')
    require(read(d/'job.json')==j and meter['failed'] and not meter['limit'] and not meter['offline']
      and meter['error']==err==read(d/'audit/provider-stop.json')['reason']
      and read(d/'audit/exit.json')['rc']==1,'not a clean exit')
    rows=host.lines(d/'physical.jsonl')
    require(len(rows)==meter['physical']*2 and len({v['uid'] for v in rows})==meter['physical']
         and sum(v.get('tokens',0) for v in rows[1::2])==meter['tokens']
         and abs(sum(v['charge'] for v in rows[1::2])-meter['spent'])<1e-6,'accounting disagreement')
    end=rows[-1]
    mode=err==evidence.s.ERROR
    if mode:
        require(evidence.s.eligible(j,d),'not an attributed mode issue')
        why='rejected_thinking'
    else:
        why=transport(end)
        require(why and end['error']==err,'unclassified provider issue')
    for n,(x,v) in enumerate(zip(rows[::2],rows[1::2]),1):
        require(x['event']=='start' and x['uid']==v['uid'] and x['body_sha']==v['body_sha'] and v['posted']
              and v['plan']==PLAN and v['trial']==j['id'] and v['task']==j['task'] and v['arm']==j['arm']
              and v['repeat']==j['repeat'] and v['physical']==n and v['attempt']==j['attempt']
              and v['provider']=='RelayCore' and v['group']==g.CFG['group'] and v['requested']==g.CFG['model']
              and v['endpoint']=='https://relay.example.invalid/v1/chat/completions' and v['route']['peer']=='offline-peer-10.invalid'
              and not v['route']['fallback'] and v['thinking']=='disabled','identity mismatch')
        t=g.TEMPS[j['arm']] if v['role'] in g.SOLVER else g.AUX
        require(v['temperature']==t,'configuration drift')
        if n<meter['physical'] or mode:
            require(v['http']==200 and v['done'] and v['tokens']>0 and not v['unknown'] and v['returned']==g.CFG['model']
                and ((v['event']=='ok' and not v['reasoning_present']) or cold_gate.recoverable(v,t)),'other outstanding request')
    return dict(job=j['id'],arm=j['arm'],task=j['task'],repeat=j['repeat'],role=end['role'],cause=why,
          original_attempt=j['attempt'],ended=end['finished'],uid=end['uid'],previous_known=meter['tokens'],
          unknown_reserve=end['reserve'] if end['unknown'] else 0,ledger=sha((d/'physical.jsonl').read_bytes()))
def inspect(jobs):
    require(not g.held() and not (S/'drain').exists() and not (F/'drain').exists(),'draining')
    require(read(S/'start.json')['tests']['files']==transfer.fingerprint(),'agent drift')
    todo={v['id']:v['attempt'] for v in read(S/'start.json')['assignments']}
    done=set();not_ready=[];found=[];good={};issued={}
    for point,j in jobs:
        folders=evidence.s.paths(j)
        require(all(x.resolve()==x for x in folders),'invalid path')
        active=[n for n,d in enumerate(folders,1) if d.exists()]
        if not active:continue
        n=active[-1];d=folders[n-1];jid=j['id']
        for v in host.lines(d/'physical.jsonl'):
            if v['event']=='ok' and v['returned']==g.CFG['model'] and not v['reasoning_present']:
                k=(j['arm'],v['role']);good[k]=max(good.get(k,''),v['finished'])
        if any((x/name).exists() for x in folders for name in ('solved.json','result.json','audit/official.json','user-stop.json')):continue
        if jid in todo and n!=todo[jid]:continue
        if not (d/'engineering.json').exists():continue
        try:
            require(n<4 and active==list(range(1,n+1)),'inspection needed')
            proof=classify(dict(j,attempt=n),d)
            found.append((folders[n].parent,point,dict(j,attempt=n+1),proof))
        except Exception as e:not_ready.append([j['arm'],j['task'],j['repeat'],str(e)[:80]])
    queue=[]
    for item in found:
        v=item[-1]
        if good.get((v['arm'],v['role']),'')>v['ended']:queue.append(item)
        else:not_ready.append([v['arm'],v['task'],v['repeat'],'check service recovery'])
    print(now(),'eligible',[(p['task'],p['arm'],p['repeat'],p['cause']) for *_,p in queue], 'review',not_ready,flush=True)
    return queue,not_ready
def start():
    require(read(F/'checks.json')['code']==sha(Path(__file__).read_bytes()) and not (F/'waiting.json').exists(),'not checked or duplicate')
    save(F/'waiting.json',dict(at=now(),plan=PLAN,pid=os.getpid()))
    while not (S/'end.json').is_file():
        if g.held() or (S/'drain').exists() or (F/'drain').exists():return
        require(progress.process(S/'pid','transfer.py'),'transfer disappeared')
        time.sleep(15)
    with (B/'queue.lock').open('a') as a,(B/'campaign.lock').open('a') as b:
        for f in (a,b):fcntl.flock(f,fcntl.LOCK_EX)
        require(read(S/'end.json')['plan']==PLAN and not (F/'start.json').exists(),'previous run incomplete')
        q0=read(S/'start.json')['assignments'];p0=host.lines(S/'progress.jsonl')
        require(len(p0)==len(q0)==len({r['job'] for r in p0}) and
          {x['id'] for x in q0}=={r['job'] for r in p0} and all(r['outcome'] in [0,1,'engineering'] for r in p0),'manual recovery required')
        jobs,mem=verify()
        q,review=inspect(jobs)
        require(len({j['id'] for _,_,j,_ in q})==len(q),'duplicate job')
        save(F/'start.json',dict(at=now(),plan=PLAN,pid=os.getpid(),review=review,proofs=[x[-1] for x in q]))
        if q:
            import route
            con,rt=route.connect('/v1/chat/completions')
            try:require(rt['peer']==con.sock.getpeername()[0]=='offline-peer-10.invalid' and not rt['fallback'],'route drift')
            finally:con.close()
            save(F/'route.json',rt)
            g._respond_one=cold_gate._respond_one
            def one(z):
                folder,p,j,proof=z
                if (F/'drain').exists() or (S/'drain').exists() or g.held():return 'deferred'
                paths=evidence.s.paths(j)
                require(not (folder/j['id']).exists() and all(not (d/n).exists() for d in paths
                     for n in ('audit/official.json','result.json','solved.json','user-stop.json')),'prior score or current attempt')
                prev=proof['original_attempt']
                require(proof==classify(dict(j,attempt=prev),paths[prev-1]),'old record changed')
                return dispatch.execute(folder,p,j,mem)
            with ThreadPoolExecutor(max_workers=8) as pool:
                fs={pool.submit(one,z):z[2] for z in q}
                for f in as_completed(fs):
                    j=fs[f];r=f.result()
                    log(F/'progress.jsonl',dict(at=now(),job=j['id'],arm=j['arm'],task=j['task'],repeat=j['repeat'],attempt=j['attempt'],outcome=r if isinstance(r,str) else r['score']))
        save(F/'end.json',dict(at=now(),plan=PLAN,jobs=len(q)))
def check():
    jobs,_=verify();q,_=inspect(jobs);kinds=set();n=0
    for folder,p,j,v in q:
        if v['cause']=='rejected_thinking':continue
        d=evidence.s.paths(j)[v['original_attempt']-1]
        e=host.lines(d/'physical.jsonl')[-1]
        assert transport(e)==v['cause']
        kinds.add(v['cause'])
        for diff in [dict(unknown=False),dict(posted=False),dict(usage={'total_tokens':10}),dict(tokens=10),
             dict(toolnames=['bash']),dict(done=True),dict(reply_sha='received'),dict(returned='other'),dict(error='another error')]:
            assert not transport(dict(e,**diff));n+=1
    print('offline tests',n,sorted(kinds))
    save(F/'checks.json',dict(plan=PLAN,at=now(),code=sha(Path(__file__).read_bytes()),negative=n,types=sorted(kinds)))
if __name__=='__main__':
    os.umask(0o077)
    F.mkdir(exist_ok=True)
    with (F/'operator.lock').open('a') as lk:
        fcntl.flock(lk,fcntl.LOCK_EX|fcntl.LOCK_NB)
        {'check':check,'start':start}[sys.argv[1]]()
