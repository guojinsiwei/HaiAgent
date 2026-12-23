"""Issue in rolling windows. Commit by issue order within a domain, independent of task speed."""
from transfer import *
from admission import Admission
from concurrent.futures import ThreadPoolExecutor,wait,FIRST_COMPLETED
from collections import Counter
from learner import choose
import fcntl,sys
N=8
def config():
    return dict(t.inputs(),version='R52-r3p',workers=N,api=4,source_campaign=TAG,commit_every=2,ordered=True)
def issue(folder,b):
    row,=b['rows']
    d=folder/digest(row['id'])[:16]
    arm=b['arms'][row['benchmark']]
    if (d/'outcome.json').exists():return read(d/'outcome.json')
    check(not (d/'parent').exists(),'incomplete previous worker, needs audit')
    return attempt(row,digest(b),**arm,root=d)
def run():
    setup()
    first=config()
    hist,tickets=audit()
    check((R3/'HOLD').read_text().startswith('R3p transfer') and not (ROOT/'HOLD').exists(),'handover')
    tag=digest(t.locked(ROOT/'campaign.json',first))
    save('ingress-start.json',gate.verify())
    old=pending(tickets)
    gate.SLOTS=Admission(4,lambda:sum(not (tickets[k][1]/'outcome.json').exists() for k in old))
    order=t.pool()
    D=t.DOMAINS
    runs=ROOT/'runs'
    runs.mkdir(exist_ok=True)
    data={};pol={};valid={d:[] for d in D}
    issued={d:[] for d in D}
    cursor={d:0 for d in D}
    jobs={};continued=set()
    used={x['task'] for x in hist}
    def register(path,b):
        row,=b['rows']
        d=row['benchmark']
        check(b['experiment']==tag and row['id'] not in used and b['phase']==row['split'] and
              b['seq']==len(issued[d]),'duplicate or drift')
        issued[d].append((path,b))
        used.add(row['id'])
    for path in sorted(runs.glob('*/batch.json')):
        register(path.parent,read(path))
    idx=sum(map(len,issued.values()))
    def save_progress(status):
        save('progress.json',dict(status=status,time=time.time(),experiment=tag,policy=pol,
            old=pending(tickets),active=list(jobs.values()),issued=idx,
            train={d:dict(committed=len(h),outcomes=dict(Counter(x['status'] for x in h))) for d,h in data.items()},
            validation={d:len(h) for d,h in valid.items()}))
    with ThreadPoolExecutor(N) as pool:
        while True:
            if (ROOT/'HOLD').exists():return save_progress('held')
            for f in list(jobs):
                if f.done():
                    result=f.result()
                    check(result['task']==jobs.pop(f),'job identity')
            for task,(ticket,directory) in tickets.items():
                if task not in continued and staged(ticket,directory) and len(jobs)+len(pending(tickets))<N:
                    continued.add(task)
                    jobs[pool.submit(transfer_child,ticket,directory)]=task
            for d in D:
                if d not in data:
                    seed=bootstrap(d,hist,tickets)
                    if not seed:continue
                    t.locked(ROOT/(d+'-seed.json'),seed)
                    data[d]=seed['history'];pol[d]=seed['policy']
                    print('DOMAIN_READY',d,len(data[d]),pol[d],flush=True)
                while cursor[d]<len(issued[d]):
                    path,b=issued[d][cursor[d]]
                    row=b['rows'][0]
                    outcome=path/digest(row['id'])[:16]/'outcome.json'
                    if not outcome.is_file():break
                    o=read(outcome)
                    check(o['experiment']==digest(b) and o['task']==row['id'] and o['split']==b['phase'] and o['domain']==d,'result drift')
                    cursor[d]+=1
                    if b['phase']=='train':
                        data[d].append(o)
                        if cursor[d]%2==0 or len(data[d])==t.TARGET[d]:
                            pol[d]=t.checkpoint(path/'checkpoint.json',pol[d],data[d])
                    else:valid[d].append(o)
            done=all(d in data and len(data[d])==t.TARGET[d] for d in D)
            phase='validation' if done else 'train'
            if done:
                t.locked(ROOT/'frozen.json',dict(policy=pol,history=digest(data),experiment=tag))
                if all(pol[d]==NATIVE or len(valid[d])==15 for d in D) and not jobs:
                    return save_progress('complete')
            ready=t.available(order)
            waiting=False
            while len(jobs)+len(pending(tickets))<N:
                if (ROOT/'HOLD').exists():break
                unfinished=[(p,b) for d in D for p,b in issued[d][cursor[d]:] if
                    b['rows'][0]['id'] not in jobs.values() and not (p/digest(b['rows'][0]['id'])[:16]/'outcome.json').exists()]
                if unfinished:
                    folder,b=unfinished[0]
                else:
                    options=[]
                    for d in D:
                        if d not in data or (done and pol[d]==NATIVE):continue
                        h=valid[d] if done else data[d]
                        ahead=len(issued[d])-cursor[d]
                        if len(h)+ahead>=(15 if done else t.TARGET[d]):continue
                        if len(h)>=4 and all(o['status']=='error' for o in h[-4:]):continue
                        if len(h)>=2 and all(o['status']=='error' for o in h[-2:]) and ahead:continue
                        if ahead>=N:continue
                        row=next((r for r in ready if r['benchmark']==d and r['split']==phase and r['id'] not in used),None)
                        if row:options.append((ahead,len(issued[d]),d,row))
                        elif d=='swegym' and read('gym_prepare.json')['status']=='preparing':waiting=True
                    if not options:break
                    _,_,d,row=min(options)
                    check(first==config(),'frozen files changed')
                    arm=dict(parent=NATIVE if done else pol[d],child=pol[d] if done else choose(pol[d],data[d]))
                    folder=runs/f'{idx:04d}'
                    folder.mkdir(exist_ok=True)
                    b=t.locked(folder/'batch.json',dict(index=idx,experiment=tag,phase=phase,seq=len(issued[d]),
                         rows=[row],arms={d:arm},history=digest(data[d]),committed=cursor[d]))
                    register(folder,b)
                    idx+=1
                jobs[pool.submit(issue,folder,b)]=b['rows'][0]['id']
            save_progress('running' if jobs or pending(tickets) else 'waiting')
            if jobs:wait(list(jobs),timeout=3,return_when=FIRST_COMPLETED)
            elif pending(tickets) or waiting:time.sleep(3)
            elif any(cursor[d]<len(issued[d]) for d in D):continue
            else:return save_progress('needs_inspection')
if __name__=='__main__':
    check(sys.argv[1:]==['start'],'use start')
    os.umask(0o077)
    with open('train.lock','a') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        run()
