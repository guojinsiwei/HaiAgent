"""8 CPU model workers. A committed first proposal is immutable even if a branch needs clean replay."""
from design import *
import fcntl,traceback,concurrent.futures,multiprocessing
from contextlib import contextmanager
OUT=R/'results'
WORK=R/'receipts'
def grammar(i):
    # Grammar fixes the wire format and available tool verbs, never files, routes or outcomes.
    k=BENCH[i['benchmark']]
    tail={'cli':r'("ls" | ("read " | "cat " | "grep " | "head ") args)',
          'swe':r'("files " | "search " | "grep " | "read ") args',
          'app':r'"{" [^{}\r\n]* ("{" [^{}\r\n]* "}" [^{}\r\n]*)? "}"'}[k]
    return 'root ::= question " || " '+tail+'\n'+r'question ::= [^|\r\n]{1,96}'+'\n'+r'args ::= [^|\r\n]+'
def init():
    global plan,model
    plan=verify();model=Model()
    assert model.identity==plan['identity']
def choose(row,v,trace,cont,folder,step):
    i=v['item'];b=i['benchmark'];st=row['state']
    meta=dict(role='proposal' if not step else 'execution',experiment=EXP,benchmark=b,task=i['task'],
        slot=row['slot'],stage=st,arm=row['hint'],blind_id=row['blind_id'],step=step,
        prefix=v['paths'][st],history=digest(cont))
    note=v['notes'][st][row['hint']]
    history=trace+cont
    p=render(i,history,note)
    if step==0:assert len(model.tokens(p))==v['tokens'][st][row['hint']]
    if len(model.tokens(p))>7800:
        # Only compress the extra post-fork observations. Never drop the common prefix.
        for cap in (1100,650,320,120):
            history=trace+[dict(t,output=t['output'][:cap]+(' [clipped]' if len(t['output'])>cap else '')) for t in cont]
            p=render(i,history,note)
            if len(model.tokens(p))<7800:break
    t=float(row['execution_T'] if step else row['propose_T'])
    raw=model.query(p,t,int(row['seed'])+step,folder,meta,154 if BENCH[b]=='app' else 114,grammar(i))
    a,sep,op=raw.partition(' || ')
    return dict(test=a.strip(),action=clean(op) if sep else '',physical_id=read(folder/'accepted.json')['physical_id'])
def run(row):
    ident=row['blind_id']
    v=plan['tasks'][row['slot']];i=v['item'];st=row['state']
    root=WORK/ident
    done=OUT/(ident+'.json')
    if done.exists():return 'existing'
    if (R/'HOLD').exists():return 'held'
    path=read(key(i))['paths'][st]
    assert digest(path)==v['paths'][st]
    for _ in range(2):
        attempt=root/('attempt-'+uuid.uuid4().hex)
        save(attempt/'start.json',dict(id=ident,pid=os.getpid(),time=now()))
        try:
            ans=choose(row,v,path,[],root/'first',0)
            record=dict(id=ident,task=i['task'],benchmark=i['benchmark'],proposal=ans,prefix=digest(path),branch=row['execute5']=='1')
            if record['branch']:
                with adapter(i).open_branch(i) as env:
                    replay(env,path)
                    save(attempt/'replayed.json',dict(verified=now(),hash=record['prefix'],length=len(path)))
                    continuation=[];good=0
                    for j in range(plan['max_attempts']):
                        pred=ans if not j else choose(row,v,path,continuation,attempt/str(j),j)
                        observed=act(env,pred['action'])
                        good+=int(observed['valid'])
                        rec=dict(observed,test=pred['test'],physical_id=pred['physical_id'])
                        save(attempt/('step-'+str(j)+'.json'),rec)
                        continuation.append(rec)
                        if good==plan['max_valid']:break
                    record.update(steps=continuation,nvalid=good,quota_met=good==5)
            record.update(attempt=attempt.name,finished=now())
            save(done,record)
            return 'executed' if record['branch'] else 'proposed'
        except Exception as ex:
            save(attempt/'error.json',dict(at=now(),reason=str(ex)[:480],traceback=traceback.format_exc()[-1200:]))
            print('ERROR',ident,type(ex).__name__,str(ex)[:100],flush=True)
            time.sleep(1)
    return 'engineering_hold'
def start():
    os.umask(0o077)
    guard=(R/'run.lock').open('a')
    fcntl.flock(guard,fcntl.LOCK_EX|fcntl.LOCK_NB)
    assert not (R/'HOLD').exists()
    p=verify()
    rows=allocation()
    todo=[r for r in rows if not (OUT/(r['blind_id']+'.json')).exists()]
    print('START',now(),os.getpid(),sha(PLAN),len(todo),flush=True)
    cnt=Counter()
    with concurrent.futures.ProcessPoolExecutor(max_workers=8,initializer=init,mp_context=multiprocessing.get_context('spawn')) as pool:
        fs={pool.submit(run,x):x['blind_id'] for x in todo}
        for f in concurrent.futures.as_completed(fs):
            state=f.result()
            cnt[state]+=1
            if sum(cnt.values())<=12 or sum(cnt.values())%20==0 or state=='engineering_hold':
                print(now(),fs[f],state,dict(cnt),flush=True)
    print('EXIT',now(),dict(cnt),flush=True)
    if (R/'report.py').exists():
        from report import status
        status()
if __name__=='__main__':start()
