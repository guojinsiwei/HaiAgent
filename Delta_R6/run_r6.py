"""Two small training waves. Only launch previously unobserved arms, after offline replay."""
import sys,time,os,fcntl,traceback,shutil
from concurrent.futures import ThreadPoolExecutor,wait,FIRST_COMPLETED
import engine,train
from engine import ROOT,check,read,digest,save,gate,lines
from protocol_r6 import fit,prepare,by_action,after,scenarios
from learn_r6 import predict
from history_r6 import ORIGIN,ID
from admission import Admission

def reservation():
    old=read(ORIGIN/'progress.json')
    check(old['experiment']==ID and not old['old'],'campaign mismatch')
    if old['status']=='complete' and not old['active']:return 0
    frozen=ORIGIN/'frozen.json'
    if not frozen.exists() or old['status']!='running' or time.time()-old['time']>90:return 4
    fr=read(frozen)
    check(fr['experiment']==ID,'unexpected validation')
    # Use a strict upper bound on concurrent old requests including unissued jobs.
    remaining=0
    for d,pol in fr['policy'].items():
        if pol==engine.NATIVE:continue
        scored=sum((p.parent/digest(b['rows'][0]['id'])[:16]/'outcome.json').exists()
                   for p in (ORIGIN/'runs').glob('*/batch.json')
                   if (b:=read(p))['phase']=='validation' and b['rows'][0]['benchmark']==d)
        remaining+=15-scored
    check(remaining>=0,'unexpected job count')
    return min(4,max(remaining,len(old['active'])))

def run_one(r,item,learned,gen):
    row,policy,audit,p,x=prepare(r,item,learned,gen)
    folder=ROOT/'runs'/digest(r['task'])[:16]
    exp=digest([gen,row['id'],policy])
    out=dict(task=r['task'],group=r['group'],split='train',state=r['state'],context=r['context'],
             origin=r['experiment'],experiment=exp,mode=item['mode'],target=item['target'])
    if folder.exists():
        old=read(folder/'outcome.json')
        check(all(old[k]==v for k,v in out.items()),'previous attempt mismatch')
        return old
    folder.mkdir()
    try:
        # Local immutable copy only. No previous jobs, solver states or workspaces are reused.
        parent=folder/'parent/audit';parent.mkdir(parents=True)
        shutil.copyfile(audit/'tape.json',parent/'tape.json')
        save(folder/'origin.json',dict(path=r['path'],prefix=p,policy=policy))
        b=engine.solve(row,'child',exp,policy,folder,p)
        check(b['environment']==x['parent']['environment'],'changed image/environment')
        a=folder/'child/audit'
        proof=read(a/'prefix-proof.json')
        check(proof['origin']==policy['r6']['origin'] and proof['experiment']==exp,'cross-run proof')
        log=lines(next((a/'kz').glob('*.jsonl')))
        t,=[e for e in log if e['event']=='train_decision']
        check(t['action']==policy[r['state']] and t['context']==r['context'] and t['generation']==gen and
              t['review']==item['review'] and t['mode']==item['mode'],'unexpected action or generation')
        events=[e for e in log if e['event'].startswith('r6_review_')]
        requested=sum(e['event']=='r6_review_requested' for e in events)
        check(requested<=int(item['review']),'review count')
        req=[e for e in lines(a/'provider-events.jsonl') if e['event']=='request']
        check(req and req[0]['logical_request']==proof['first_paid_logical'],'prefix billed')
        out.update(status='matched',new=dict(score=b['score'],tokens=b['tokens'],policy={**engine.NATIVE,r['state']:t['action']}),
            versions=b['versions'],physical=b['physical'],requested=requested,events=events)
        old=by_action(r)
        native=old.get('native',out['new'])
        alt=old.get(item['target'],out['new'])
        out.update(native=native,alternative=alt,regression=alt['score']<native['score'])
    except Exception as exc:
        (folder/'failure.log').write_text(traceback.format_exc())
        out.update(status='error',reason=type(exc).__name__)
    save(folder/'outcome.json',out)
    print('R6_RESULT',row['id'],out['status'],out.get('regression'),flush=True)
    return out

def main(start):
    engine.setup()
    h=read('history-r6.json');rows=h['rows']
    index={r['task']:r for r in rows}
    chk=read('replayed.json')
    items,support=scenarios(rows)
    initial=fit(rows)
    check(0<len(items)<=7 and chk['source']==engine.SOURCE and chk['history']==digest(h)
          and chk['items']==items and chk['policy']==initial['rules'] and chk['review_support']==support
          and chk['config']==digest(train.inputs()),'repeat preflight after changes')
    for i in items:
        m,=[z for z in chk['checks'] if z['task']==i['task'] and z['mode']==i['mode']]
        check(m['physical']==0 and m['context']==index[i['task']]['context'] and
              m['action']==('native' if i['mode']=='control' else i['target']),'missing replay')
    waves=[[],[]]
    for mode in ['transfer','control']:
        block=[i for i in items if i['mode']==mode]
        waves[0]+=block[:1];waves[1]+=block[1:]
    cfg=dict(version='Delta2-Evo-R6.0',source=engine.SOURCE,inputs=chk['config'],history=digest(h),
        protocol='matched missing training arms only',waves=waves,verify=digest(chk),model=gate.MODEL,
        endpoint=gate.ENDPOINT,peer=gate.PEER,review_support=support,api_slots=4,branch_cny=50)
    print('R6_CHECKED',digest(cfg),[len(w) for w in waves],reservation(),flush=True)
    if not start:return
    tag=digest(train.locked(ROOT/'campaign.json',cfg))
    (ROOT/'runs').mkdir(exist_ok=True)
    results=[];skipped=[];active={};wave=0
    gate.SLOTS=Admission(4,reservation)
    def status(stage):
        save('progress.json',dict(status=stage,time=time.time(),experiment=tag,wave=wave,source=engine.SOURCE,
            generation=gen,policy=learned['rules'],total=len(items),active=[i['task'] for i in active.values()],
            old_reserved=reservation(),matched=[x['task'] for x in results if x['status']=='matched'],
            failed=[x['task'] for x in results if x['status']=='error'],skipped=skipped))
    def stopped():
        return (ROOT/'HOLD').exists() or (ORIGIN/'HOLD').exists()
    for wave,block in enumerate(waves+[[]]):
        rebuilt,compound=after(rows,results)
        learned=fit(rebuilt)
        snapshot=dict(campaign=tag,wave=wave,feedback=digest(results),policy=learned,compound=compound,
                      direct_pairs=len(rebuilt),history=digest(rebuilt))
        gen=digest(train.locked(ROOT/('generation-%d.json'%wave),snapshot))
        print('R6_GENERATION',wave,gen,learned['rules'],flush=True)
        waiting=[]
        for i in block:
            r=index[i['task']]
            if i['mode']=='transfer' and (predict(learned,'appworld',r['state'],r['context'])!=i['target']
              or any(z['mode']=='transfer' and z.get('regression') for z in results)):
                skipped.append(dict(task=i['task'],reason='transfer_not_supported'))
            else:waiting.append(i)
        batch={}
        with ThreadPoolExecutor(4) as pool:
            while waiting or active:
                for f in list(active):
                    if f.done():
                        z=f.result()
                        batch[z['task']]=z
                        del active[f]
                blocked=stopped() or any(z['status']=='error' for z in batch.values())
                while not blocked and waiting and len(active)<4-reservation():
                    check(digest(train.inputs())==cfg['inputs'] and digest(read('history-r6.json'))==cfg['history'],'drift')
                    save('ingress-start.json',gate.verify())
                    i=waiting.pop(0)
                    active[pool.submit(run_one,index[i['task']],i,learned,gen)]=i
                if active:
                    status('running')
                    wait(list(active),timeout=5,return_when=FIRST_COMPLETED)
                elif blocked:break
                elif waiting:status('waiting_for_R52_capacity');time.sleep(12)
        results.extend(batch[i['task']] for i in block if i['task'] in batch)
        save('results.json',results)
        if stopped() or any(z['status']=='error' for z in results):
            return status('needs_inspection')
    status('complete')

if __name__=='__main__':
    os.umask(0o077)
    check(sys.argv[1:] in (['check'],['start']),'check or start')
    with open('r6.lock','a') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        try:main(sys.argv[1]=='start')
        except Exception:
            save('interruption.json',dict(time=time.time(),reason=traceback.format_exc()[-1200:]))
            raise
