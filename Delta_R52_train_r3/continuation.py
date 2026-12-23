"""Import verified R1/R2 results once; original policies for targeted fresh starts."""
from concurrent.futures import ThreadPoolExecutor,wait,FIRST_COMPLETED
import fcntl,time
from engine import ROOT,digest,check,read,save,attempt,WORKER,gate
from drain import OLD,OLD_ID
from learner import learn

from engine import lines
KNOWN={
 'appworld:60d0b5b_1':'prefix_unsafe_tool',
 'appworld:e7a10f8_1':'prefix_unsafe_tool',
 'swegym:python__mypy-13489':'grader_interrupted',
 'swegym:facebookresearch__hydra-1616':'pytest_snail_teardown',
 'appworld:afc0fce_2':'gpt_corrupt_stream_metered',
 'swegym:facebookresearch__hydra-921':'pytest_snail_teardown',
 'appworld:2a163ab_1':'gpt_stream_missing_final_receipt',
 'swegym:python__mypy-14569':'gpt_failed_missing_usage',
 'appworld:cf6abd2_3':'gpt_stream_transport_error',
 'swegym:pandas-dev__pandas-53671':'gpt_failed_missing_usage',
 'appworld:b7a9ee9_1':'prefix_unsafe_tool',
 'swegym:pandas-dev__pandas-51206':'gpt_failed_missing_usage',
 'appworld:287e338_3':'prefix_unsafe_tool',
 'swegym:conan-io__conan-16103':'gpt_invalid_sse_json',
 'appworld:27e1026_2':'prefix_unsafe_tool'}
def previous():
    seed=read(OLD/'recovery/seed.json')
    check(seed['campaign']==OLD_ID and seed['digest']==digest([seed['history'],seed['policy']]),'old seed')
    h=[x for group in seed['history'].values() for x in group]
    check(len(h)==len({x['task'] for x in h})==10 and all(x['split']=='train' for x in h),'seed history')
    return h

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
    if p.is_file() and 'grader_interrupted' in read(p).get('issues',[]):return 'grader_interrupted'
    for arm in ('child','parent'):
        file=d/arm/'audit/provider-events.jsonl'
        if not file.is_file():continue
        events=lines(file)
        if events and events[-1]['event']=='reconciliation_required':return events[-1]['reason']
        resp=[e for e in events if e['event']=='response']
        if resp and resp[-1].get('code')=='gpt_corrupt_stream_metered' and events[-1]['event']=='settlement_accepted':
            return resp[-1]['code']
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
    first=OLD.parent/'delta-r52-train-20261215-r1'
    for x in previous():
        task=x['task']
        check(task not in jobs,'duplicate previous')
        if task not in KNOWN:continue
        i=1 if 'pandas' in task else 2
        path=first/'runs'/f"{i:04d}"
        b=read(path/'batch.json')
        r,=[r for r in b['rows'] if r['id']==task]
        key=digest(task)[:16]
        d=OLD/'recovery'/key if i==1 else path/key
        if i==1:
            ticket=read(d/'ticket.json')
            check(ticket['row']==r and ticket['arms']==b['arms'][r['benchmark']] and digest(ticket)==x['experiment'],'old policy')
        else:check(digest(b)==x['experiment'],'old batch')
        check(read(d/'outcome.json')==x and r['split']=='train' and all(r[k]==v for k,v in lookup[task].items()),'old repair')
        jobs[task]=(b,r,d)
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
                if task not in queue and read(d/'outcome.json')['status']=='error' and failures(d) in (
                    'held_before_start','gpt_invalid_sse_json','gpt_stream_transport_error','gpt_failed_missing_usage',
                    'gpt_stream_missing_final_receipt','gpt_corrupt_stream_metered'):
                    if failures(d)=='held_before_start':queue.insert(3,task)
                    else:queue.append(task)
            for task in queue:
                if len(futures)+len(active)>=4:break
                if task in started:continue
                b,r,d=jobs[task]
                check(read(d/'outcome.json')['status'] in ('error','ineligible'),'repeat would duplicate good result')
                arms=b['arms'][r['benchmark']]
                ticket=dict(experiment=tag,fromExperiment=read(d/'outcome.json')['experiment'],task=task,row=r,arms=arms,
                            issue=failures(d),priorOutcome=digest(read(d/'outcome.json')))
                folder=base/digest(task)[:16]
                folder.mkdir(exist_ok=True)
                locked(folder/'ticket.json',ticket)
                print('CONTINUE_CHILD' if ticket['issue']=='held_before_start' else 'FRESH_REPAIR',task,ticket['issue'],flush=True)
                exp=digest(ticket)
                if ticket['issue']=='held_before_start':
                    # A clean parent is already scored, the child has never contacted the provider.
                    # Finish this pair once under the original experiment identity and prefix costs.
                    from engine import make
                    exp=digest(b)
                    check(r['benchmark']=='swegym' and not (d/'child/audit/provider-events.jsonl').exists()
                          and read(d/'parent/job.json')==make(r,'parent',exp,arms['parent'])
                          and read(d/'parent/result.json')==read(d/'outcome.json')['parent']
                          and read(d/'parent/audit/pair-transport.json')['ok']
                          and read(d/'parent/audit/official.json')['score']==read(d/'parent/result.json')['score'],
                          'unsafe transfer')
                    link=folder/'parent'
                    if not link.exists():link.symlink_to(d/'parent',target_is_directory=True)
                    check(link.resolve()==(d/'parent').resolve(),'parent drift')
                futures[pool.submit(attempt,r,exp,**arms,root=folder)]=task
                started.add(task)
            save('recovery-progress.json',dict(activeR2=active,repairing=list(futures.values()),
                completed={t:o['status'] for t,o in completed.items()},pending=[t for t in queue if t not in started]))
            if not active and not futures and len(completed)==len(queue):break
            if not futures:time.sleep(3);continue
            for f in wait(futures,timeout=4,return_when=FIRST_COMPLETED).done:
                task=futures.pop(f)
                o=f.result()
                ticket=read(base/digest(task)[:16]/'ticket.json')
                expected=ticket['fromExperiment'] if ticket['issue']=='held_before_start' else digest(ticket)
                check(o['task']==task and o['experiment']==expected,'repair identity')
                completed[task]=o
    with (OLD/'train.lock').open('a') as lk:
        fcntl.flock(lk,fcntl.LOCK_EX)
        check(batches()==old,'old dispatch resumed')
        for o in previous():
            history[o['domain']].append(completed.get(o['task'],o))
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

