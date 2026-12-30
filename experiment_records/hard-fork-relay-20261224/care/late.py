"""A single post-handoff pass over subsequent, settled mode rejections only."""
import sys,os,fcntl,time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor,as_completed
from pathlib import Path
from after import (B,C,PRIMARY,NEXT,ENTRY,PLAN,check_design,clean,scan,require,reconcile,
                   stopped,read,save,log,now,sha,host,ds,run)
HERE=C/'late'
def stop():
    return stopped() or (HERE/'STOP').exists() or (HERE/'DRAIN').exists()
def audit(jobs):
    s=scan(jobs)
    hold=read(C/'waiting.json')
    require(hold['plan']==PLAN and read(C/'audit.json')['script']==sha((C/'after.py').read_bytes()),'primary mismatch')
    reserved={v['id'] for v in hold['whitelist']}
    blocked={x['job'] for x in s['unknown']}
    ok=set();declined=Counter();found=[];review=[];checks=0
    for p,j in jobs:
        for d in (PRIMARY/j['id'],NEXT/j['id']):
            file=d/'physical.jsonl'
            if not file.exists():continue
            import json
            for line in file.read_bytes().splitlines(keepends=True):
                if not line.endswith(b'\n'):continue
                v=json.loads(line)
                if v['event']=='start':continue
                if v.get('unknown'):blocked.add(j['id'])
                if v['event']=='ok' and not v.get('unknown') and not v.get('reasoning_present') and v.get('returned')==v['requested']=='deepseek-v4.1-flash-1214':
                    ok.add(v['body_sha'])
                elif v.get('error')=='thinking on':declined[v['body_sha']]+=1
    by_id={j['id']:j for p,j in jobs}
    for v in s['queue']:
        k=v['id']
        if k in reserved or k in blocked or (NEXT/k).exists():continue
        j=by_id[k];d=PRIMARY/k
        seq=host.lines(d/'physical.jsonl');meter=read(d/'meter.json')
        body=seq[-1]['body_sha']
        for changes in ({'unknown':True},{'done':False},{'temperature':-1},{'request_id':None},
              {'toolnames':['bash']},{'returned':'other'},{'charge':999},{'http':429},{'retry':0}):
            try:reconcile(j,seq[:-1]+[dict(seq[-1],**changes)],meter)
            except RuntimeError:checks+=1
            else:raise ValueError('invalid classification')
        row=dict(proof=v,body=body,rejections=declined[body],seen_clean=body in ok)
        if declined[body]>=8 and body not in ok:review.append(row)
        else:found.append(row)
    return dict(at=now(),plan=PLAN,ready=found,wait_same_body=review,exceptions=s['manual'],unknown=s['unknown'],tests=checks,code=sha(Path(__file__).read_bytes()))
def report(doc):
    print('qualified',len(doc['ready']),'waiting on same input recovery',len(doc['wait_same_body']),
          'unknown',len(doc['unknown']),'negative cases',doc['tests'],flush=True)
def wait():
    stamp=read(HERE/'checked.json')
    require(stamp['plan']==PLAN and stamp['code']==sha(Path(__file__).read_bytes())
       and stamp['tests']>0 and not stop() and not (HERE/'waiting.json').exists(),'not admitted')
    save(HERE/'waiting.json',dict(plan=PLAN,at=now(),pid=os.getpid(),code=stamp['code']))
    while not (C/'end.json').is_file():
        if stop():return
        pid=read(C/'waiting.json')['pid']
        require(Path('/proc',str(pid),'cwd').resolve()==B,'primary helper gone')
        time.sleep(30)
    with (C/'handoff.lock').open('a') as h,(B/'queue.lock').open('a') as x,(B/'campaign.lock').open('a') as y:
        for f in (h,x,y):fcntl.flock(f,fcntl.LOCK_EX)
        require(not stop() and not (HERE/'intent.json').exists() and stamp['code']==sha(Path(__file__).read_bytes()),'hold or duplicate')
        require(read(B/'end.json')['plan']==read(C/'end.json')['plan']==PLAN and read(B/'stage.json')['stage']=='complete','wrong predecessor')
        expected={r['id'] for r in read(ENTRY)['queue']}
        history=host.lines(C/'progress.jsonl')
        require(len(expected)==len(history) and {r['id'] for r in history}==expected and
                all(r['outcome'] in (0,1,'engineering') for r in history),'previous work still pending')
        require({d.name for d in NEXT.iterdir()}==expected and not any(P.name!='02' for P in NEXT.parent.iterdir()),'other repairs exist')
        jobs,mem=check_design()
        doc=audit(jobs);report(doc)
        approved={w['proof']['id']:w['proof'] for w in doc['ready']}
        require(not set(approved)&expected and len(approved)==len(doc['ready']) and not stop(),'queue drift')
        if approved:doc['route']=run.verify_peer()
        save(HERE/'intent.json',doc)
        def one(p,j):
            if stop():return 'held'
            require(clean(j)==approved[j['id']],'evidence changed')
            return ds.execute(NEXT,p,dict(j,attempt=2),mem)
        with ThreadPoolExecutor(max_workers=8) as pool:
            fs={pool.submit(one,p,j):j for p,j in jobs if j['id'] in approved}
            for f in as_completed(fs):
                r=f.result()
                log(HERE/'progress.jsonl',dict(at=now(),id=fs[f]['id'],outcome=r if isinstance(r,str) else r['score']))
        save(HERE/'end.json',dict(plan=PLAN,at=now(),attempted=len(approved)))
if __name__=='__main__':
    os.umask(0o077)
    HERE.mkdir(exist_ok=True)
    require(HERE.resolve()==HERE and B==Path.cwd() and B.name=='hard-fork-relay-20261224','scope')
    if sys.argv[1:]==['check']:
        result=audit(check_design()[0]);report(result)
        save(HERE/('snapshot.json' if (HERE/'waiting.json').exists() else 'checked.json'),result)
    elif sys.argv[1:]==['wait']:
        with (HERE/'lock').open('a') as lk:
            fcntl.flock(lk,fcntl.LOCK_EX|fcntl.LOCK_NB)
            wait()
    else:raise SystemExit('check or wait')
