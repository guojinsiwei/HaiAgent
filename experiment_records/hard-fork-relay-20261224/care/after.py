"""One bounded handoff of reconciled failures only, after the original 45-job queue."""
import fcntl,sys,time,os
from pathlib import Path
from collections import Counter
from concurrent.futures import as_completed, ThreadPoolExecutor
C=Path(__file__).resolve().parent
B=C.parent
sys.path.insert(0,str(B))
from infra_tb import read,sha,save,log,now
import dispatch as ds, fork_gate as g, host, run
from fork_gate import require
PLAN='5fa5fdbda6d748b3e73c0d5610c5fa310ac2957cbde8033735128426175fed7e'
REASON='provider emitted reasoning on four attempts'
PRIMARY=B/'runs'
NEXT=B/'restarts'/'02'
ENTRY=C/'intent.json'
def stopped():
    return (g.held() or (B/'DRAIN-NEW').exists() or (C/'STOP').exists() or (C/'DRAIN').exists())
def check_design():
    require(B==Path.cwd()==Path('/EXAMPLE_WORKSPACE/motivation-classics-20261220/hard-fork-relay-20261224'),'wrong experiment')
    plan,points,mem=ds.prepare()
    require(plan['id']==PLAN==read(B/'verified.json')['plan']==read(B/'launched.json')['id']
            and plan==read(B/'design.json'),'frozen plan mismatch')
    jobs=list(ds.jobs(plan,points))
    require([j for p,j in jobs]==read(B/'schedule.json') and len({j['id'] for p,j in jobs})==45,'queue mismatch')
    return jobs,mem
def reconcile(j,ps,m):
    require(m['failed'] and m['error']==REASON and not m['limit'] and not m['offline'],'not a mode rejection')
    require(8<=len(ps)==m['physical']*2 and len({v['uid'] for v in ps})==m['physical'],'receipt count')
    ends=ps[1::2]
    for n,(x,y) in enumerate(zip(ps[::2],ends),1):
        require(x['event']=='start' and y['event'] in ('error','ok') and x['uid']==y['uid'] and
            x['body_sha']==y['body_sha'] and y['physical']==n and y['plan']==PLAN and y['trial']==j['id'] and
            y['task']==j['task'] and y['arm']==j['arm'] and y['repeat']==j['repeat'] and y['attempt']==1,'wrong job')
        require(y['posted'] and not y['unknown'] and y['http']==200 and y['done'] and y.get('request_id')
            and y.get('completion_id') and y['tokens']==y['usage']['total_tokens']>0,'unsettled request')
        rt=y['route']
        require(y['provider']=='RelayCore' and y['group']==g.CFG['group']
          and y['endpoint']=='https://relay.example.invalid/v1/chat/completions' and y['requested']==y['returned']==g.CFG['model']
          and rt['peer']=='offline-peer-10.invalid' and not rt['fallback'] and len(rt['origins'])==2
          and all((v['country'],v['city'],v['ip'])==('GB','London',rt['peer']) for v in rt['origins']),'identity drift')
        t=g.TEMPS[j['arm']] if y['role'] in g.SOLVER else g.AUX
        require(y['thinking']=='disabled' and y['temperature']==t and (y.get('echo') is None or abs(float(y['echo'])-t)<.0001),'profile mismatch')
        require((y['event']=='ok' and not y['reasoning_present']) or g.recoverable(y,t),'unrelated error')
    tail=ends[-4:]
    require(all(e['event']=='error' for e in tail)
        and [e['retry'] for e in tail]==[0,1,2,3]
        and len({(e['logical'],e['body_sha']) for e in tail})==1,'rejection sequence')
    require(sum(y['tokens'] for y in ends)==m['tokens'] and abs(sum(y['charge'] for y in ends)-m['spent'])<1e-7,'meter mismatch')
    return tail
def clean(j):
    d=PRIMARY/j['id']
    require(d.resolve()==d and NEXT.resolve()==NEXT and not (NEXT/j['id']).exists(),'newer attempt')
    require(not any((d/p).exists() for p in ('audit/official.json','solved.json','result.json','user-stop.json')),'retained')
    require(read(d/'job.json')==j and read(d/'engineering.json')['error']==REASON==read(d/'audit/provider-stop.json')['reason']
         and read(d/'audit/exit.json')['rc']==1,'not a terminal mismatch')
    m=read(d/'meter.json');ps=host.lines(d/'physical.jsonl')
    reject=reconcile(j,ps,m)
    refused=[v for v in host.lines(d/'audit/host-ledger.jsonl') if v['event']=='rejected_thinking'][-4:]
    require(len(refused)==4 and all(v['uid']==r['uid'] and v['tools_executed']==0 for v,r in zip(refused,reject)),'tool delivery')
    return dict(task=j['task'],arm=j['arm'],repeat=j['repeat'],id=j['id'],role=reject[-1]['role'],
        end=reject[-1]['finished'],prior_tokens=m['tokens'],ledger=sha((d/'physical.jsonl').read_bytes()))
def scan(jobs):
    queue=[];unknown=[];review=[];healthy={};obs=Counter()
    for p,j in jobs:
        d=PRIMARY/j['id']
        if not (d/'job.json').exists(): continue
        events=(d/'physical.jsonl')
        if events.exists():
            for raw in events.read_bytes().splitlines(keepends=True):
                if not raw.endswith(b'\n'):continue
                v=g.json.loads(raw)
                if v['event']=='start':continue
                if v.get('unknown'):
                    unknown.append(dict(job=j['id'],task=j['task'],arm=j['arm'],repeat=j['repeat'],
                        request_id=v.get('request_id'),uid=v['uid'],reserve=v['charge'],time=v['started']))
                if v['event']=='ok' and v['returned']==v['requested']==g.CFG['model'] and not v['reasoning_present'] and not v.get('unknown'):
                    k=(j['arm'],v['role']);healthy[k]=max(healthy.get(k,''),v['finished'])
        if (d/'audit/official.json').exists():obs['graded']+=1;continue
        if not (d/'engineering.json').exists():obs['active']+=1;continue
        try:queue.append(clean(j))
        except (RuntimeError,KeyError,OSError,ValueError) as e:review.append(dict(id=j['id'],reason=str(e)[:70]))
    valid=[]
    for v in queue:
        if healthy.get((v['arm'],v['role']),'')>v['end']:valid.append(v)
        else:review.append(dict(id=v['id'],reason='no newer valid reply for this arm and role'))
    return dict(plan=PLAN,at=now(),queue=valid,unknown=unknown,manual=review,counts=obs)
def test(jobs):
    doc=scan(jobs);count=0
    for v in doc['queue']:
        j=next(j for p,j in jobs if j['id']==v['id']);d=PRIMARY/j['id']
        events=host.lines(d/'physical.jsonl');meter=read(d/'meter.json')
        for delta in (dict(unknown=True),dict(done=False),dict(request_id=None),dict(returned='drift'),
            dict(temperature=-1),dict(toolnames=['bash']),dict(http=400),dict(retry=2),dict(body_sha='changed')):
            try:reconcile(j,events[:-1]+[dict(events[-1],**delta)],meter)
            except RuntimeError:count+=1
            else:raise ValueError('unsafe admission')
    doc.update(negative_tests=count,script=sha(Path(__file__).read_bytes()))
    save(C/'audit.json',doc)
    print('ready',[(v['task'],v['arm'],v['repeat']) for v in doc['queue']],'unknown',len(doc['unknown']),'manual',len(doc['manual']),'negative tests',count)
def handoff():
    proof=read(C/'audit.json')
    require(not stopped() and not ENTRY.exists() and not (C/'waiting.json').exists() and proof['plan']==PLAN
      and proof['script']==sha(Path(__file__).read_bytes()) and proof['negative_tests']==9*len(proof['queue'])>0,'unchecked handoff')
    save(C/'waiting.json',dict(at=now(),pid=os.getpid(),plan=PLAN,whitelist=proof['queue']))
    while not (B/'end.json').is_file():
        if stopped():return
        pid=read(B/'launched.json')['pid']
        require(Path('/proc',str(pid),'cwd').resolve()==B,'primary lost before completion')
        time.sleep(20)
    with (B/'queue.lock').open('a') as x,(B/'campaign.lock').open('a') as y:
        for f in (x,y):fcntl.flock(f,fcntl.LOCK_EX)
        end=read(B/'end.json')
        require(not stopped() and not ENTRY.exists() and end['plan']==PLAN and end['attempted']==45
            and end['graded']+end['engineering']==45 and read(B/'stage.json')['stage']=='complete','primary not complete')
        jobs,mem=check_design()
        current=scan(jobs);valid={v['id']:v for v in current['queue'] if v in proof['queue']}
        require(not (B/'restarts').exists() and len(valid)==len(proof['queue']) and not current['counts'].get('active'),'queue changed')
        rt=run.verify_peer()
        require(not stopped() and not (C/'STOP').exists(),'on hold')
        save(ENTRY,dict(plan=PLAN,at=now(),pid=os.getpid(),route=rt,queue=list(valid.values())))
        def launch(p,j):
            if stopped():return 'held'
            require(clean(j)==valid[j['id']],'proof changed')
            return ds.execute(NEXT,p,dict(j,attempt=2),mem)
        with ThreadPoolExecutor(max_workers=8) as pool:
            fs={pool.submit(launch,p,j):j for p,j in jobs if j['id'] in valid}
            for f in as_completed(fs):
                out=f.result();j=fs[f]
                log(C/'progress.jsonl',dict(at=now(),id=j['id'],attempt=2,outcome=out if isinstance(out,str) else out['score']))
        save(C/'end.json',dict(at=now(),plan=PLAN,count=len(fs)))
if __name__=='__main__':
    os.umask(0o077)
    if sys.argv[1:] == ['check']:test(check_design()[0])
    elif sys.argv[1:] == ['wait']:
        with (C/'handoff.lock').open('a') as lk:
            fcntl.flock(lk,fcntl.LOCK_EX|fcntl.LOCK_NB);handoff()
    else:raise SystemExit('check or wait')
