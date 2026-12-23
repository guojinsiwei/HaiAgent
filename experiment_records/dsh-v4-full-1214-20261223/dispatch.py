"""Single DSH writer. Prior voluntary submissions are referenced read-only."""
from collections import Counter,deque
from concurrent.futures import ThreadPoolExecutor,wait,FIRST_COMPLETED
import os,sys,time,traceback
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
            retry=hold.get('reason')=='provider-unavailable' and arg<3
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
    # Only a transient outage recorded by this release can be rechecked.
    for delay in (0,120,300,600,900,1800):
        require_mini_off()
        if gate.held():
            marker=B/'HOLD'
            if not marker.is_file() or (ROOT/'HOLD').exists():return False
            h=read(marker)
            if h.get('plan')!=plan['id'] or h.get('reason')!='provider-unavailable':return False
            pause=delay or 120
            snapshot('waiting_for_provider',next_check_epoch=time.time()+pause,active=[])
            until=time.monotonic()+pause
            while time.monotonic()<until:
                require_mini_off()
                time.sleep(min(5,max(0,until-time.monotonic())))
            require(read(marker)==h and not (ROOT/'HOLD').exists(),'changed hold')
            marker.rename(B/('provider-outage-'+str(time.time_ns())+'.json'))
        if gate.held():return False
        snapshot('checking_provider',active=[])
        if gate.probe():
            emit(event='provider_ready',spent=gate.spent())
            return True
    return False

if __name__=='__main__':
    lockfiles=locks()
    require(sys.argv[1:]==['--run'],'use --run')
    plan,mem=prepare()
    require(plan['workers']==8 and plan['api_slots']==4 and plan['cap'] is plan['turns'] is plan['batch_ceiling_cny'] is None,'limit mismatch')
    carried={tuple(e['job']):e['score'] for e in plan['inherited']}
    require(len(carried)==19 and not set(carried).intersection(map(tuple,plan['restart_from_seed'])),'overlap')
    points={p['id']:p for p in plan['points']}
    gate.initialize(plan)
    try:
        if not (B/'offline-check.json').exists() or read(B/'offline-check.json')['verified']!=plan['id']:
            snapshot('checking_containers',active=[])
            exercise(plan,mem)
        proof=read(B/'offline-check.json')
        observations={x['point']:x['observations'] for x in proof['checks'] if x['arms']==list(ARMS)}
        require(proof['verified']==plan['id'] and set(observations)==set(points) and not proof['paid'],'invalid replay')
        require(prepare()[0]==plan,'release changed')
        if not (B/'design.json').exists():save(B/'design.json',plan)
        emit(event='sealed',plan=plan['id'],pid=os.getpid(),jobs=len(plan['jobs']),inherited=len(carried),
             restarted=len(plan['restart_from_seed']),to_run=len(plan['jobs'])-len(carried))
        for n in range(4):
            if all(inspect(j)[0]=='graded' for j in plan['jobs']):
                dispatch()
                break
            if not provider_ready():
                snapshot('paused',active=[])
                break
            require_mini_off()
            if dispatch()!='paused' or not (B/'HOLD').exists():break
    except Exception as exc:
        snapshot('needs_review',error=redact(exc)[:300])
        raise
