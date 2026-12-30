"""One isolated, resumable mixed benchmark campaign. Existing attempts are never overwritten."""
from concurrent.futures import ThreadPoolExecutor, as_completed
import fcntl, os, sys, traceback, tempfile, time
from pathlib import Path
from infra_tb import read, save, serial, sha, now, log, redact
from settings200 import CFG, ARMS, METHOD, CAP, TEMPS, AUX
import fork_gate, limit200, host, points_mix, bank_tb
from fork_gate import require
B=Path(__file__).resolve().parent

PREVIOUS=B.parent/'mixed-fork-relay-75-20261224'

def prepare():
    points=read(B/'targets.json')
    require(points==points_mix.build() and len(points)==5,'source selection drift')
    retrieval=bank_tb.retrieve(points)
    memories={}
    for pt in points:
        t=pt['task']
        m=read(B/'memory'/(t+'.json'))
        src,_=retrieval[t]
        require(m['task']==t and m['source']==src['task'] and m['source'] not in retrieval and
                m['trace_sha']==src['trace_sha'] and m['sha']==sha(m['memory'].encode()),'memory drift')
        memories[t]=m
    require(read(PREVIOUS/'design.json')['id']=='f40ca28bff0cf287dcfd1def1d00b013758159e82b003bba819d82244eae1922','preflight provenance')
    logs=[r for r in host.lines(PREVIOUS/'preflight/physical.jsonl') if r['event']=='ok']
    require({(r['arm'],r['temperature']) for r in logs if r.get('toolnames')==['check'] and
             r['requested']==r['returned']==CFG['model'] and r['group']==CFG['group'] and not r['unknown']
             and r['route']['peer']=='offline-peer-10.invalid' and not r.get('reasoning_present') and not r['route']['fallback']}==set(TEMPS.items()),'missing temperature check')
    cohort=[dict(benchmark=p['benchmark'],task=p['task'],point=p['id'],image=p['image'],initial_sha=p['initial_sha'],
                 prefix_sha=sha(serial(p['records'])),cut=p['cut'],memory_sha=memories[p['task']]['sha'],
                 source=memories[p['task']]['source']) for p in points]
    files={n.name:sha(n.read_bytes()) for n in sorted(B.iterdir()) if n.suffix in ('.py','.mjs','.yml') and n.name!='status.py'}
    plan=dict(name=B.name,cohort=cohort,cfg=CFG,arms=list(ARMS),method=METHOD,temperature=TEMPS,
              auxiliary_temperature=AUX,cap=None,batch_ceiling_cny=None,turns=CAP,maxRequests=400,
              maxTools=600,seconds=7200,workers=8,model_slots=4,repeats=3,preflight_origin=PREVIOUS.name,preflight_sha=sha((PREVIOUS/'preflight/physical.jsonl').read_bytes()),bank_index=bank_tb.INDEX,v4=host.V4,
              dsh='0.2.0-rc.2',profile=fork_gate.profile(),files=files)
    plan['id']=sha(serial(plan))
    limit200.install()
    fork_gate.initialize(plan)
    return plan,points,memories

def jobs(plan,points,smoke=False):
    for r in range(1,2 if smoke else plan["repeats"]+1):
        for i in range(len(points)):
            p=points[(i+r-1)%len(points)]
            for k in range(3):
                arm=ARMS[(k+i+r-1)%3]
                jid=sha(serial([plan['id'],p['id'],arm,r,smoke]))
                yield p,dict(id=jid,experiment=plan['id'],point=p['id'],task=p['task'],benchmark=p['benchmark'],
                       workspace='/app',source=host.V4 if arm=='delta_v4' else None,
                       repeat=r,arm=arm,phase='smoke' if smoke else 'formal',cfg=CFG,wall=7200,
                       prefix_seconds=0,prefix_requests=0,prefix_spent=0,prefix_tokens=0,attempt=1)

def execute(folder,p,j,memories):
    d=folder/j['id']
    if d.exists():return 'already_attempted'
    if fork_gate.held():return 'held'
    if (B/'DRAIN-NEW').exists():return 'deferred'
    d.mkdir(parents=True,exist_ok=False)
    save(d/'job.json',j)
    label=[j[k] for k in ('task','arm','repeat')]
    print(now(),'START',*label,flush=True)
    try:
        result=host.run(d,p,j,memories[j['task']] if j['arm']=='rb' else None)
        save(d/'result.json',result)
        print(now(),'END',*label,result.get('score','offline'),result['tokens'],flush=True)
        return result
    except Exception as e:
        save(d/('user-stop.json' if (B/'USER-STOP').exists() else 'engineering.json'),dict(at=now(),error=redact(e),trace=traceback.format_exc()[-1800:]))
        print(now(),'ERROR',*label,redact(e),flush=True)
        if j['phase']=='smoke': raise
        return 'engineering'

def main():
    mode=sys.argv[1]
    require(mode in ('offline','run') and not fork_gate.held(),'campaign on hold or incorrect command')
    os.umask(0o077)
    with (B/'campaign.lock').open('a') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        plan,points,memories=prepare()
        if mode=='offline':
            folder=Path(tempfile.mkdtemp(dir=B,prefix='smoke-'))
            print('smoke',folder,plan['id'],flush=True)
            with ThreadPoolExecutor(6) as pool:
                fs=[pool.submit(execute,folder,p,j,memories) for p,j in jobs(plan,points,True)]
                results=[f.result() for f in fs]
                require(len(results)==15 and all(r['offline'] for r in results),'offline jobs')
                for p in points:
                    matches=[r for r in results if r['point']==p['id']]
                    require(len({r['observations'] for r in matches})==1 and
                            len({r['arm'] for r in matches})==3,'unpaired observations')
                require(all(r['score']==0 for r in results),'nonzero before solve')
            save(B/'verified.json',dict(plan=plan['id'],folder=folder.name,at=now(),smoke=15,initial_failed=5))
            print('PASS: 15 native sessions, 5 verified zero checkpoints x 3 arms',flush=True)
            return
        require(read(B/'launched.json')['id']==plan['id'] and not (B/'runs').exists(),'not admitted')
        require(read(B/'verified.json')['plan']==plan['id'],'offline verification drift')
        if (B/'design.json').exists(): require(read(B/'design.json')==plan,'changed campaign')
        else:save(B/'design.json',plan)
        queue=list(jobs(plan,points))
        require(len(set(j['id'] for _,j in queue))==len(queue)==45,'invalid schedule')
        save(B/'schedule.json',[j for _,j in queue])
        folder=B/'runs'
        folder.mkdir(exist_ok=True)
        print('plan',plan['id'],'pid',os.getpid(),flush=True)
        with ThreadPoolExecutor(plan['workers']) as pool:
            fs=[pool.submit(execute,folder,p,j,memories) for p,j in queue]
            for f in as_completed(fs):
                v=f.result()
                log(B/'progress.jsonl',dict(time=now(),outcome=v if isinstance(v,str) else v['score']))
        save(B/'end.json',dict(plan=plan['id'],at=now(),attempted=len(list(folder.glob('*/job.json'))),
             graded=len(list(folder.glob('*/audit/official.json'))),engineering=len(list(folder.glob('*/engineering.json')))))
if __name__=='__main__': main()
