"""One-lock transfer after the first operator drains. No additional logical branches."""
import tempfile,os,sys,time,fcntl,shutil
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor, as_completed
from collections import Counter
from driver import B, R, PLAN, verify, read, save, sha, log, now, require, g, host, dispatch
import cold_gate, evidence
from current import process
S=R/'transfer'
def fingerprint():
    return {n:sha((R/n).read_bytes()) for n in ('driver.py','gate_repair.py','settled.py','cold_gate.py','evidence.py','transfer.py')}
def reserved(jobs):
    require(not g.held() and read(S/'intent.json')['plan']==PLAN,'hold or scope')
    traces=host.lines(S/'reserved.jsonl')
    marks={t['id']:t for t in traces}
    assert len(marks)==len(traces)==57
    result=[]
    for p,j in jobs:
        d=B/'runs'/j['id']
        if j['id'] not in marks:continue
        require(d.resolve()==d and not (d/'reserved.json').is_symlink()
            and list(d.iterdir())==[d/'reserved.json'] and read(d/'reserved.json')==marks[j['id']]
            and marks[j['id']]['phase']=='reserved_not_started' and marks[j['id']]['plan']==PLAN
            and not any(x.exists() for x in evidence.s.paths(j)[1:]),'not a clean reservation')
        result.append((B/'runs',p,j,dict(kind='reserved')))
    require(len(result)==len(traces),'reserved scope')
    return result
def test():
    from unittest.mock import patch
    jobs,mem=verify()
    require(len(reserved(jobs))==57,'reservation count')
    evidence.audit(jobs,False)
    ids=read(R/'interrupted-original.json')['failed']
    x=next(j for _,j in jobs if j['id'] in ids and ids[j['id']]['reason']=='thinking on')
    original=next(v for v in host.lines(B/'runs'/x['id']/'physical.jsonl') if v.get('error')=='thinking on')
    reject=next(v for f in (B/'restarts'/'02').glob('*/physical.jsonl') for v in host.lines(f) if evidence.empty400(v))
    assert all(not evidence.empty400(dict(reject,**values)) for values in
      ({'posted':False},{'reply_sha':'filled'},{'http':401},{'tokens':3},{'request_id':None},
       {'returned':'another'},{'unknown':False},{'error':'HTTP 400: specific'},{'toolnames':['bash']}))
    g._respond_one=cold_gate._respond_one
    for n in (0,1,2,3,4,400):
        with tempfile.TemporaryDirectory(dir=R) as tmp:
            d=Path(tmp);a=d/'audit';a.mkdir()
            save(a/'solver-start.json',dict(monotonic=time.monotonic()))
            state=g._state(7200);bodies=[];sleeps=[]
            def simulate(payload,ctx,role):
                i=len(bodies); bodies.append(sha(cold_gate.serial(payload)))
                r=dict(reject if n==400 else original,logical=1,retry=i,uid='test'+str(i),body_sha=bodies[-1])
                if i<n:
                    log(d/'physical.jsonl',r);raise cold_gate.client.RelayError(r['error'])
                log(d/'physical.jsonl',dict(r,event='ok',error=None,reasoning_present=False))
                return dict(id='ok',model=g.CFG['model'],choices=[dict(message=dict(content='OK',tool_calls=[]))],usage=r['usage'])
            with patch.object(cold_gate.client,'send',simulate),patch.object(cold_gate.time,'sleep',sleeps.append),patch.object(cold_gate,'_halt',side_effect=AssertionError('global pause')):
                try:
                    result=g._respond(dict(x,attempt=3),a,False,state,dict(role='solver',number=1,max_tokens=16384,tools=[],messages=[]))
                    assert n<4 and result['content']=='OK' and not result['calls']
                except RuntimeError as exc:
                    assert (n==4 and str(exc)==evidence.s.ERROR) or (n==400 and str(exc)==reject['error'])
            assert sleeps==([65,135,265][:min(n,3)] if n!=400 else [])
            assert len(set(bodies))==1 and len(bodies)==state['count']==(1 if n==400 else min(n+1,4))
            assert state['decisions']==1 and not (a/'device/tools.jsonl').exists()
            assert state['tokens']==(0 if n==400 else state['count']*original['tokens'])
            if n==400:assert state['spent']==reject['reserve']
    save(S/'test.json',dict(at=now(),plan=PLAN,files=fingerprint(),tests=15))
    print('offline OK 15, 57 reservations')
def start():
    receipt=read(S/'test.json')
    require(receipt['files']==fingerprint() and receipt['plan']==PLAN,'untested release')
    require(not (S/'start.json').exists() and not g.held() and not process(R/'handoff.pid','settled.py'),'coordinator')
    save(S/'waiting.json',dict(plan=PLAN,at=now(),pid=os.getpid()))
    while not (R/'end.json').exists():
        require(not g.held() and process(R/'pid','driver.py'),'old coordinator incomplete')
        time.sleep(12)
    with (B/'queue.lock').open('a') as a, (B/'campaign.lock').open('a') as b:
        for f in (a,b):fcntl.flock(f,fcntl.LOCK_EX)
        require(read(R/'end.json')['plan']==PLAN and not (S/'start.json').exists() and not g.held()
          and receipt['files']==fingerprint(),'status change')
        jobs,mem=verify();pending=reserved(jobs)
        complete=host.lines(R/'progress.jsonl')
        excluded={r['job'] for r in complete if r['outcome']=='already_attempted'}
        require(len(complete)==len({r['job'] for r in complete})==74 and
                excluded=={j['id'] for _,_,j,_ in pending},'previous dispatcher incomplete')
        retry=evidence.audit(jobs,True)
        import route
        con,rt=route.connect('/v1/chat/completions')
        try:require(rt['peer']==con.sock.getpeername()[0]=='offline-peer-10.invalid' and not rt['fallback'],'route')
        finally:con.close()
        # Interleave the recovered interrupted jobs and the untouched queue, 8 slots total.
        work=[]
        for i in range(max(len(pending),len(retry))):
            if i<len(pending):work.append(pending[i])
            if i<len(retry):work.append(retry[i])
        require(len({j['id'] for _,_,j,_ in work})==len(work) and len(work)<=75,'duplicate')
        require(not g.held(),'stop')
        archive=S/'reservations';archive.mkdir()
        save(S/'start.json',dict(plan=PLAN,at=now(),route=rt,pid=os.getpid(),tests=receipt,
             assignments=[dict(id=j['id'],attempt=j['attempt'],proof=proof) for folder,p,j,proof in work]))
        for folder,_,j,_ in pending:
            d=folder/j['id']
            require(list(d.iterdir())==[d/'reserved.json'] and not (archive/j['id']).exists(),'reservation changed')
            d.rename(archive/j['id'])
        g._respond_one=cold_gate._respond_one
        def one(entry):
            folder,p,j,why=entry
            if (S/'drain').exists():return 'deferred'
            require(not any((d/'audit/official.json').exists() or (d/'solved.json').exists() for d in evidence.s.paths(j)),'grading conflict')
            return dispatch.execute(folder,p,j,mem)
        with ThreadPoolExecutor(max_workers=8) as pool:
            fs={pool.submit(one,z):z[2] for z in work}
            for f in as_completed(fs):
                j=fs[f];r=f.result()
                log(S/'progress.jsonl',dict(at=now(),job=j['id'],arm=j['arm'],task=j['task'],
                  repeat=j['repeat'],attempt=j['attempt'],outcome=r if isinstance(r,str) else r['score']))
        save(S/'end.json',dict(plan=PLAN,at=now(),outcomes=Counter(str(x['outcome']) for x in host.lines(S/'progress.jsonl'))))
if __name__=='__main__':
    os.umask(0o077)
    with (S/'operator.lock').open('a') as lk:
        fcntl.flock(lk,fcntl.LOCK_EX|fcntl.LOCK_NB)
        {'check':test,'start':start}[sys.argv[1]]()
