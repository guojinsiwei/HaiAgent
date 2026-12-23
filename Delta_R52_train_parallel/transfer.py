"""Load R3 by domain. Never consume an incomplete pair or replay a paid attempt."""
from engine import *
import train as t,continuation as c
from learner import learn
R3=ROOT.parent/'delta-r52-train-20261215-r3'
TAG='e008ac6cb3cda65cd3b86a834670d527e5914ec25e632d95874ab2b6b363358b'
def audit():
    cfg=read(R3/'campaign.json')
    check(digest(cfg)==TAG and cfg['worker']==WORKER and cfg['source']==SOURCE,'R3 binding')
    check(not list((R3/'runs').glob('*/batch.json')),'R3 regular work has begun')
    for name,h in cfg['hashes'].items():
        check(hashlib.sha256((R3/name).read_bytes()).hexdigest()==h,'R3 drift '+name)
        if name not in ('engine.py','delta2_evo/deployment/gate.py','delta2_evo/deployment/launch.py'):
            check(hashlib.sha256((ROOT/name).read_bytes()).hexdigest()==h,'copy drift '+name)
    batches=c.batches()
    jobs=c.assessed(batches,t.pool())
    history=c.previous()
    for b in batches:
        results={r['id']:c.restored(*jobs[r['id']]) for r in b['rows']}
        check(digest(results)==read(c.OLD/'runs'/f"{b['index']:04d}"/'done.json')['results'],'R2 changes')
        history.extend(results.values())
    tickets={}
    for f in (R3/'recovery').glob('*/ticket.json'):
        ticket=read(f)
        task=ticket['task']
        b,r,d=jobs[task]
        check(ticket['experiment']==TAG and ticket['row']==r and ticket['priorOutcome']==digest(read(d/'outcome.json'))
              and ticket['arms']==b['arms'][r['benchmark']] and f.parent.name==digest(task)[:16],'R3 ticket')
        tickets[task]=(ticket,f.parent)
    check(len(history)==len(set(x['task'] for x in history))==42 and len(tickets)==16 and set(c.KNOWN)<=tickets.keys(),'missing R3 tasks')
    return history,tickets

def identity(ticket):
    return ticket['fromExperiment'] if ticket['issue']=='held_before_start' else digest(ticket)
def pending(tickets):
    return [k for k,(ticket,d) in tickets.items() if not (d/'outcome.json').is_file()]

def staged(ticket,d):
    if not (d/'outcome.json').exists():return False
    return read(d/'outcome.json')['status']=='error' and c.failures(d)=='held_before_start'
def transfer_child(ticket,d):
    task=ticket['task']
    exp=identity(ticket)
    row=ticket['row']
    check(staged(ticket,d) and not (d/'child/audit/provider-events.jsonl').exists()
          and read(d/'parent/job.json')==make(row,'parent',exp,ticket['arms']['parent'])
          and read(d/'parent/result.json')==read(d/'outcome.json')['parent']
          and read(d/'parent/audit/official.json')['score']==read(d/'parent/result.json')['score']
          and read(d/'parent/audit/pair-transport.json')['ok'],'already paid or invalid child')
    home=ROOT/'continuing'/d.name
    home.mkdir(parents=True,exist_ok=True)
    link=home/'parent'
    if not link.exists():link.symlink_to(d/'parent',target_is_directory=True)
    check(link.resolve()==(d/'parent').resolve(),'wrong parent')
    t.locked(home/'ticket.json',ticket)
    print('CHILD_ONLY',task,flush=True)
    return attempt(row,exp,**ticket['arms'],root=home)
def bootstrap(domain,history,tickets):
    data=[]
    for x in history:
        if x['domain']!=domain:continue
        task=x['task']
        if task in tickets:
            ticket,d=tickets[task]
            if not (d/'outcome.json').exists():return
            if staged(ticket,d):
                d=ROOT/'continuing'/d.name
                if not (d/'outcome.json').exists():return
            x=read(d/'outcome.json')
            check(x['task']==task and x['experiment']==identity(ticket) and x['split']=='train' and x['domain']==domain,'R3 outcome')
            if x['status']=='matched':
                for a in ['parent','child']:
                    check(read(d/a/'result.json')==x[a] and x[a]['policy']==ticket['arms'][a] and
                         read(d/a/'audit/official.json')==dict(id=task,score=x[a]['score']),'R3 receipts')
                check(read(d/'child/audit/prefix-proof.json')['verified'] and x['parent']['environment']==x['child']['environment'],'pair')
        data.append(x)
    pol,reasons=learn(NATIVE,data)
    return dict(domain=domain,history=data,policy=pol,decisions=reasons,source=TAG,digest=digest(data))
if __name__=='__main__':
    h,j=audit()
    print('verified',len(h),pending(j))
    for d in t.DOMAINS:
        seed=bootstrap(d,h,j)
        print(d,seed and seed['policy'])
