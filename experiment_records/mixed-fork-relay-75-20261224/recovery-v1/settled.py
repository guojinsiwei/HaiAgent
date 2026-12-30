"""Offline audit and one bounded handoff for settled thinking-mode interruptions."""
import os, sys, fcntl, time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from driver import R, B, verify, repair, PLAN, g, require, dispatch, host, read, save, sha, log, now

ERROR = 'provider emitted reasoning on four attempts'
WORK = R/'handoff'
def paths(j):
    return [B/'runs'/j['id'], *(B/'restarts'/('%02d'%n)/j['id'] for n in (2,3,4))]

def eligible(j,d):
    require(not (d/'solved.json').exists() and not (d/'result.json').exists(),'submission exists')
    require(read(d/'engineering.json')['error']==ERROR,'unknown fault')
    m=read(d/'meter.json')
    require(m['error']==ERROR and m['failed'] and not m['limit'] and not m['offline'],'bad meter')
    ev=host.lines(d/'physical.jsonl')
    starts=[r for r in ev if r['event']=='start']
    ends=[r for r in ev if r['event']!='start']
    require(len(ends)>=4 and len(ends)==len(starts)==m['physical']
           and sum(v['tokens'] for v in ends)==m['tokens'] and
           len({v['uid'] for v in starts})==len(starts),'unbalanced receipts')
    for x,y in zip(starts,ends):
        require(x['uid']==y['uid'] and x['body_sha']==y['body_sha'] and y['plan']==PLAN
           and y['attempt']==j['attempt'] and y['trial']==j['id'] and y['task']==j['task']
           and y['arm']==j['arm'] and y['repeat']==j['repeat'] and y['posted'] and not y['unknown']
           and y['done'] and y['http']==200 and y['returned']==y['requested']==g.CFG['model']
           and y['route']['peer']=='offline-peer-10.invalid' and not y['route']['fallback'],'unconfirmed receipt')
        t=g.TEMPS[j['arm']] if y['role'] in g.SOLVER else g.AUX
        require(y['temperature']==t and ((y['event']=='ok' and not y['reasoning_present'])
               or repair.recoverable(y,t)),'mixed failure')
    tail=ends[-4:]
    require([v['retry'] for v in tail]==[0,1,2,3] and all(v['event']=='error' for v in tail) and
            len({(v['body_sha'],v['logical']) for v in tail})==1,'not consecutive thinking errors')
    return dict(task=j['task'],arm=j['arm'],repeat=j['repeat'],previous=j['attempt'],
                physical=m['physical'],tokens=m['tokens'],ledger=sha((d/'physical.jsonl').read_bytes()),
                body=tail[0]['body_sha'])

def choose(jobs, final=False):
    q=[]; ok=set(); seen=Counter(); bad=[]
    initial=read(R/'interrupted-original.json')['failed']
    for point,j in jobs:
        hist=paths(j)
        a=2 if j['id'] in initial else 1
        require(not any(x.is_symlink() or x.resolve()!=x for x in hist),'path mismatch')
        d=hist[a-1]
        if any(x.exists() for x in hist[a:]):seen['later attempt']+=1;continue
        if not (d/'job.json').exists():
            require(not final,'queue incomplete')
            seen['waiting']+=1;continue
        jj=dict(j,attempt=a)
        require(read(d/'job.json')==jj,'job drift')
        if any((x/'audit/official.json').exists() for x in hist):
            seen['graded']+=1
            for rec in host.lines(d/'physical.jsonl'):
                if rec['event']=='ok' and not rec['reasoning_present']:ok.add(rec['body_sha'])
            continue
        if not (d/'engineering.json').exists():
            require(not final,'still active')
            seen['running']+=1;continue
        if read(d/'engineering.json')['error']!=ERROR:
            seen['manual']+=1;continue
        try: proof=eligible(jj,d)
        except Exception as e:
            bad.append([j['task'],j['arm'],j['repeat'],str(e)[:90]])
            seen['manual']+=1;continue
        q.append((hist[a].parent,point,dict(j,attempt=a+1),proof))
    for _,_,j,p in q:
        p['same_input_passed_transport']=p['body'] in ok
    seen['eligible']=len(q)
    print(now(),dict(seen),[(p['task'],p['arm'],p['repeat'],p['same_input_passed_transport']) for *_,p in q],bad,flush=True)
    return q

def handoff():
    require(not WORK.exists() and not g.held(),'already used or stop')
    # Wait outside the model/worker pool. Do not overlap a live dispatcher.
    while not (R/'end.json').is_file():
        if g.held():return
        pid=int((R/'pid').read_text())
        require(Path('/proc',str(pid),'cwd').resolve()==B,'dispatcher gone before end marker')
        time.sleep(15)
    with (B/'queue.lock').open('a') as a,(B/'campaign.lock').open('a') as b:
        for stream in (a,b):fcntl.flock(stream,fcntl.LOCK_EX)
        require(not g.held() and read(R/'end.json')['plan']==PLAN and not WORK.exists(),'held')
        progress=host.lines(R/'progress.jsonl')
        require(len({r['job'] for r in progress})==len(progress)==74,'incomplete scheduler')
        jobs,mem=verify()
        require(sha((R/'gate_repair.py').read_bytes())==read(R/'plan.json')['gate'],'gate drift')
        q=choose(jobs,final=True)
        # No additional sampling for persistent input-specific failures without inspection.
        q=[item for item in q if item[3]['same_input_passed_transport']]
        require(len(q)<=8,'multiple affected branches need service audit')
        WORK.mkdir()
        save(WORK/'audit.json',dict(at=now(),plan=PLAN,pid=os.getpid(),queue=[z[3] for z in q]))
        if q:
            import route
            con,rt=route.connect('/v1/chat/completions')
            try: require(rt['peer']==con.sock.getpeername()[0]=='offline-peer-10.invalid' and not rt['fallback'],'route')
            finally: con.close()
            save(WORK/'route.json',rt)
            g._respond_one=repair._respond_one
            with ThreadPoolExecutor(max_workers=8) as pool:
                fs={pool.submit(dispatch.execute,folder,pt,j,mem):j for folder,pt,j,proof in q}
                for f in as_completed(fs):
                    j=fs[f];r=f.result()
                    log(WORK/'progress.jsonl',dict(at=now(),job=j['id'],attempt=j['attempt'],
                         outcome=r if isinstance(r,str) else r['score']))
        save(WORK/'end.json',dict(at=now(),plan=PLAN,attempted=len(q)))
if __name__=='__main__':
    os.umask(0o077)
    if sys.argv[1]=='check':choose(verify()[0])
    elif sys.argv[1]=='handoff':handoff()
    else:raise ValueError('check|handoff')
