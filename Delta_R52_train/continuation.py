"""Import verified R1 results once; original policies for targeted fresh starts."""
from concurrent.futures import ThreadPoolExecutor,wait,FIRST_COMPLETED
import fcntl,time
from engine import ROOT,digest,check,read,save,attempt,WORKER,gate
from drain import OLD,OLD_ID
from learner import learn

KNOWN={'swegym:facebookresearch__hydra-1265':'pytest_snail_teardown',
       'swegym:pandas-dev__pandas-53671':'prefix_state_mismatch',
       'appworld:76f2c72_1':'prefix_unsafe_tool',
       'swegym:iterative__dvc-2112':'prefix_state_mismatch'}
def directory(batch,task):
    return OLD/'runs'/f"{batch['index']:04d}"/digest(task)[:16]
def failures(d):
    # R1 checks HOLD before launching a child. A staged but never dispatched
    # child cannot be treated as a model failure or as an official zero.
    f=d/'failure.log'
    if f.exists() and 'ValueError: paid entry held' in f.read_text() and not (d/'child/audit/host-ledger.jsonl').exists():
        return 'held_before_start'
    p=d/'parent/scratch/grader.json'
    if p.is_file() and read(p).get('issues')==['pytest_snail_teardown']:return 'pytest_snail_teardown'
    for f in ('child/audit/prefix-error.json','parent/audit/prefix-skip.json'):
        if (d/f).is_file():return read(d/f)['reason']
    return None

def batches():
    cfg=read(OLD/'campaign.json')
    check(digest(cfg)==OLD_ID and cfg['worker']==WORKER and cfg['model']==gate.MODEL and
          cfg['peer']==gate.PEER and cfg['workers']==4,'old protocol')
    b=[read(p) for p in sorted((OLD/'runs').glob('*/batch.json'))]
    check(len(b)>=3 and all(x['index']==i and x['experiment']==OLD_ID and x['phase']=='train'
          for i,x in enumerate(b)),'unexpected campaign')
    return b

def assessed(old,ready):
    lookup={r['id']:r for r in ready}
    jobs={}
    for b in old:
        for r in b['rows']:
            task=r['id']
            check(task not in jobs and task==lookup[task]['id'] and
                  all(r[k]==v for k,v in lookup[task].items()) and r['split']=='train','task drift')
            jobs[task]=(b,r,directory(b,task))
    for task,issue in KNOWN.items():
        d=jobs[task][2]
        check(failures(d)==issue and read(d/'outcome.json')['status'] in ('error','ineligible'),'not affected '+task)
    return jobs

def restored(b,row,d):
    task=row['id']
    o=read(d/'outcome.json')
    check(o['task']==task and o['experiment']==digest(b) and o['split']=='train' and
          o['domain']==row['benchmark'] and o['group']==row['group'],'old result mismatch')
    if o['status']=='matched':
        check(o['parent']['environment']==o['child']['environment'],'environment mismatch')
        for arm in ('parent','child'):
            a=d/arm/'audit'
            j=read(d/arm/'job.json')
            check(j['task']==task and j['experiment']==digest(b) and j['policy']==b['arms'][o['domain']][arm] and
                  j['source']==read(OLD/'campaign.json')['source'] and j['arm']==arm,'arm mismatch')
            check(read(d/arm/'result.json')==o[arm] and o[arm]['policy']==j['policy'] and
                  read(a/'official.json')==dict(id=task,score=o[arm]['score']),'score mismatch')
            t=read(a/'pair-transport.json')
            check(t['ok'] and not t['unsettled'] and t['tokens']==o[arm]['physical'] and
                  t['tokens']+j['prefix_tokens']==o[arm]['tokens'],'transport mismatch')
        proof=read(d/'child/audit/prefix-proof.json')
        check(proof['verified'] and proof['prefix_sha256']==o['prefix']['sha'] and
              proof['state_sha256']==o['prefix']['state_sha'],'pair mismatch')
    return o

def resume(tag,ordered,locked,history,policy):
    base=ROOT/'recovery'
    base.mkdir(exist_ok=True)
    if (base/'seed.json').is_file():
        state=read(base/'seed.json')
        check(state['campaign']==tag and state['from']==OLD_ID and
              state['digest']==digest([state['history'],state['policy']]),'seed hash mismatch')
        for d,h in state['history'].items():
            history[d].extend(h)
        policy.update(state['policy'])
        return
    while not (ROOT/'handover.json').exists():
        if (ROOT/'HOLD').exists():raise RuntimeError('held')
        time.sleep(2)
    handoff=read(ROOT/'handover.json')
    old=batches()
    check((OLD/'HOLD').exists() and old[-1]['index']==handoff['batch'] and
          handoff['experiment']==OLD_ID,'not handed off')
    jobs=assessed(old,ordered)
    queue=list(KNOWN)
    started=set()
    completed={}
    with ThreadPoolExecutor(4) as pool:
        futures={}
        while True:
            if (ROOT/'HOLD').exists():raise RuntimeError('held')
            active=[]
            for task,(b,r,d) in jobs.items():
                if not (d/'outcome.json').is_file():
                    active.append(task)
                    continue
                # If another branch from the final wave hit the same grep bug, include it.
                if task not in queue and (failures(d)=='held_before_start' or
                        (failures(d)=='prefix_state_mismatch' and is_group_order(d))):
                    queue.append(task)
            for task in queue:
                if len(futures)+len(active)>=4:break
                if task in started:continue
                b,r,d=jobs[task]
                check(read(d/'outcome.json')['status'] in ('error','ineligible'),'repeat would duplicate good result')
                arms=b['arms'][r['benchmark']]
                ticket=dict(experiment=tag,fromExperiment=digest(b),task=task,row=r,arms=arms,
                            issue=failures(d),priorOutcome=digest(read(d/'outcome.json')))
                folder=base/digest(task)[:16]
                folder.mkdir(exist_ok=True)
                locked(folder/'ticket.json',ticket)
                print('FRESH_REPAIR',task,ticket['issue'],flush=True)
                futures[pool.submit(attempt,r,digest(ticket),**arms,root=folder)]=task
                started.add(task)
            save('recovery-progress.json',dict(activeR1=active,repairing=list(futures.values()),
                completed={t:o['status'] for t,o in completed.items()},pending=[t for t in queue if t not in started]))
            if not active and not futures and len(completed)==len(queue):break
            if not futures:time.sleep(3);continue
            for f in wait(futures,timeout=4,return_when=FIRST_COMPLETED).done:
                task=futures.pop(f)
                o=f.result()
                check(o['task']==task and o['experiment']==digest(read(base/digest(task)[:16]/'ticket.json')),'repair identity')
                completed[task]=o
    with (OLD/'train.lock').open('a') as lk:
        fcntl.flock(lk,fcntl.LOCK_EX)
        check(batches()==old,'old dispatch resumed')
        for b in old:
            path=OLD/'runs'/f"{b['index']:04d}"
            summary=read(path/'done.json')
            originals={r['id']:restored(*jobs[r['id']]) for r in b['rows']}
            check(digest(originals)==summary['results'],'original records changed')
            policy.update(summary['policy'])
            for task,o in originals.items():
                history[o['domain']].append(completed.get(task,o))
    decisions={}
    for d,h in history.items():
        policy[d],decisions[d]=learn(policy[d],h)
    locked(base/'seed.json',dict(campaign=tag,history=history,policy=policy,decisions=decisions,
           replaced=queue,digest=digest([history,policy]),**{'from':OLD_ID}))
    print('HANDOVER_COMPLETE',len(jobs),len(queue),policy,flush=True)

def is_group_order(d):
    import json
    def observations(arm):
        f,=(d/arm/'audit/kz').glob('*.jsonl')
        out=[]
        with f.open() as stream:
            for line in stream:
                e=json.loads(line)
                if e['event']=='train_decision':break
                if e['event']=='outcome':out.append(e['evidence'])
        return out
    p,c=observations('parent'),observations('child')
    if len(p)!=len(c):return False
    return any(a['tool']==b['tool']=='grep' and a['command']==b['command'] and
               a['stdout']!=b['stdout'] and sorted(a['stdout'].split('\n\n'))==sorted(b['stdout'].split('\n\n'))
               for a,b in zip(p,c))
