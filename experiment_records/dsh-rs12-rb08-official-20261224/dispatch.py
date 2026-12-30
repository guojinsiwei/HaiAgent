"""Single DSH writer. No inheritance across campaigns."""
from collections import Counter,deque
from concurrent.futures import ThreadPoolExecutor,wait,FIRST_COMPLETED
import os,sys,time,traceback
from pathlib import Path
from pinned import B,OLD,ROOT,ARMS,prepare,locks,require_mini_off,read,save,serial,sha,now,require
from preflight import job,exercise,host,gate
from roll_run import grade_one
from wire import log,redact

def emit(**fields):
    row=dict(at=now(),**fields)
    log(B/'activity.jsonl',row)
    print(row,flush=True)

def snapshot(phase,**kw):
    state=dict(plan=plan['id'],phase=phase,at=now(),pid=os.getpid(),accounted_bound_cny=gate.spent(),
               limit_cny=plan['batch_ceiling_cny'],**kw)
    save(B/'state.json',state)

def dest(j):
    return B/'runs'/j[0]/str(j[1])/j[2]

def inspect(j):
    p=dest(j)
    if tuple(j) in carried:
        require(not p.exists(),'unexpected duplicate of retained grade')
        return 'graded',carried[tuple(j)]
    attempts=sorted(p.glob('attempt-*'))
    for n,d in enumerate(attempts,1):
        require(not d.is_symlink() and d.name==f'attempt-{n:02d}' and read(d/'job.json')==job(plan,j,'formal',n),'slot drift')
        if (d/'official.json').is_file():
            g=read(d/'official.json')
            require(d==attempts[-1] and g['plan']==plan['id'] and [g['point'],g['repeat'],g['arm']]==j
                    and g['score'] in (0,1) and g['patch_sha256']==sha((d/'workspace.diff').read_bytes()),'bad grade')
            return 'graded',g['score']
        if (d/'solved.json').exists():
            require(d==attempts[-1],'superseded solve')
            return ('grade',d) if not (d/'assessment-error.json').exists() else ('failed',None)
        require((d/'interruption.json').is_file(),'unresolved execution '+str(d))
        if not read(d/'interruption.json')['retry'] or n>=3:
            return 'failed',None
    return 'new',len(attempts)+1

def launch(j):
    stage,arg=inspect(j)
    require(stage in ('grade','new'),'duplicate dispatch')
    if stage=='new':
        if gate.held():return 'paused',None
        d=dest(j)/f'attempt-{arg:02d}'
        d.mkdir(mode=0o700,parents=True,exist_ok=False)
        work=job(plan,j,'formal',arg)
        save(d/'job.json',work)
        p=points[j[0]]
        try:
            record=host.run(d,p,work,mem[p['task']] if j[2]=='rb' else None,gate.gate)
            require(record['observations']==observations[j[0]],'observation mismatch')
        except Exception as exc:
            hold=read(B/'HOLD') if (B/'HOLD').exists() else {}
            retry=False
            note=dict(at=now(),job=j,stage='solve',retry=retry,hold=hold.get('reason'),error=redact(exc)[:290])
            save(d/'interruption.json',note)
            traceback.print_exc()
            return ('paused' if retry else 'failed'),note
    else:
        d=arg
        record=read(d/'solved.json')
    try:
        require(record['plan']==plan['id'] and not record['offline'] and record['observations']==observations[j[0]]
                and [record['point'],record['repeat'],record['arm']]==j,'wrong solve')
        return 'graded',grade_one(d,record)
    except Exception as exc:
        note=dict(at=now(),job=j,stage='grade',error=redact(exc)[:300])
        save(d/'assessment-error.json',note)
        traceback.print_exc()
        return 'failed',note

def dispatch():
    pending=deque()
    graded={}
    failed=[]
    for j in plan['jobs']:
        status,v=inspect(j)
        if status=='graded':graded[tuple(j)]=v
        elif status=='failed':failed.append(j)
        else:pending.append(j)
    active={}
    def status(phase):
        scores={a:[s for j,s in graded.items() if j[2]==a] for a in ARMS}
        snapshot(phase,active=list(active.values()),pending=len(pending),scored=len(graded),failed=len(failed),
                 arms={a:dict(passed=sum(v),scored=len(v)) for a,v in scores.items()})
    errors=0
    with ThreadPoolExecutor(max_workers=plan['workers']) as pool:
        while pending or active:
            while pending and len(active)<plan['workers'] and not gate.held() and errors<3:
                j=pending.popleft()
                active[pool.submit(launch,j)]=j
                emit(event='launch',job=j)
            if not active:break
            status('draining' if gate.held() or errors>=3 else 'running')
            done,_=wait(active,timeout=5,return_when=FIRST_COMPLETED)
            for fut in done:
                j=active.pop(fut)
                kind,info=fut.result()
                emit(event=kind,job=j,result=info)
                if kind=='graded':
                    graded[tuple(j)]=info
                    errors=0
                elif kind=='failed':
                    failed.append(j)
                    errors+=1
                else:pending.append(j)
    phase='complete' if len(graded)==len(plan['jobs']) else ('paused' if gate.held() else 'needs_review')
    status(phase)
    emit(event=phase,scored=len(graded),failed=len(failed),pending=len(pending),spent=gate.spent())
    return phase

def provider_ready():
    from pinned import drained
    from precheck import verify
    drained()
    proof=verify(plan)
    c,q=gate.client.route.connect()
    c.close()
    require(q['peer']==gate.client.route.PIN and not q['fallback'] and gate.client.token(gate.CFG['group']),'official only')
    emit(event='validation_accepted',plan=plan['id'],paid_checks=proof.get('calls'),spent=gate.spent())
    return True

def offline_ok(plan):
    from pinned import PRIOR,PRIOR_ID
    proof=read(B/'offline-check.json')
    ref=read(PRIOR/'offline-check.json')
    a={x['point']:x['observations'] for x in proof['checks'] if x['arms']==list(ARMS)}
    require(proof['verified']==plan['id'] and ref['verified']==PRIOR_ID and not proof['paid'] and
            len(a)==5 and a=={x['point']:x['observations'] for x in ref['checks']},'different fork observations')
    return a

if __name__=='__main__':
    from pinned import drained,PRIOR,PRIOR_ID
    from precheck import validate,verify
    import decision_feedback,fcntl
    os.umask(0o077)
    args=sys.argv[1:]
    require(args in (['--run'],['--wait'],['--offline']), 'use --wait, --run or --offline')
    guard=(B/'queue.lock').open('a')
    fcntl.flock(guard,fcntl.LOCK_EX|fcntl.LOCK_NB)
    plan,mem=prepare()
    require(plan['cap'] is plan['batch_ceiling_cny'] is None and len(plan['jobs'])==100,'budget/roster drift')
    decision_feedback.install()
    carried={}
    points={p['id']:p for p in plan['points']}
    if args==['--offline']:
        require(not (B/'runs').exists() and not (B/'validation').exists(),'already attempted')
        gate.initialize(plan)
        exercise(plan,mem)
        print('zero calls, matched observations',len(offline_ok(plan)),plan['id'])
        sys.exit()
    (B/'dispatch.pid').write_text(str(os.getpid())+'\n')
    if args==['--wait']:
        require(not (B/'runs').exists() and not (B/'validation').exists(),'previously initiated')
        while True:
            st=read(PRIOR/'state.json')
            require(st['plan']==PRIOR_ID and not gate.held(),'stopped or plan changed')
            require_mini_off()
            if st['phase'] in ('complete','needs_review') and not Path('/proc',str(st['pid'])).exists():break
            require(st['phase'] in ('running','draining','complete','needs_review'),'previous job held')
            snapshot('waiting_for_r2',active=[],pending=100,previous_scored=st.get('scored'),previous_pending=st.get('pending'))
            time.sleep(10)
    lockfiles=locks()
    drained()
    require(prepare()[0]==plan and not gate.held(),'source drift')
    gate.initialize(plan)
    try:
        if not (B/'validation.json').exists():
            require(not (B/'runs').exists() and not (B/'validation').exists(),'unfinished canary')
            snapshot('checking_containers',active=[])
            exercise(plan,mem)
            observations=offline_ok(plan)
            snapshot('validating',active=[])
            validate(plan)
        else:observations=offline_ok(plan)
        verify(plan)
        require(prepare()[0]==plan,'release changed')
        if not (B/'design.json').exists():save(B/'design.json',plan)
        emit(event='sealed',plan=plan['id'],pid=os.getpid(),jobs=100,inherited=0)
        if all(inspect(j)[0]=='graded' for j in plan['jobs']):dispatch()
        elif provider_ready():dispatch()
    except Exception as exc:
        snapshot('needs_review',active=[],error=redact(exc)[:300])
        raise
