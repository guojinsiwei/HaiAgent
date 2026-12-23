"""Preserve the sealed design and supersede only the Solver-turn limit after cutover."""
from guard import B,D,PID,PLAN,ROLES,read,save,now,alive
import os,sys,time,fcntl,runpy,tempfile
sys.path.insert(0,str(B))
import fork_gate as gate, host, dispatch
from pinned import sha,serial,locks,require_mini_off

CAP=200
respond_original=gate._respond
reason_original=host.end_reason

def capped(job,audit,offline,state,q):
    if q.get('role') in ROLES and state['decisions']>=CAP:
        assert state['decisions']==CAP
        raise gate.Limit('solver_turns')
    return respond_original(job,audit,offline,state,q)

def reason(meter,rc,elapsed,events,tools,offline):
    assert meter['solver']<=CAP
    if meter['limit']=='solver_turns':
        assert meter['solver']==CAP and not meter['failed'] and not meter['offline'] and not offline
        assert CAP<=meter['physical']<=400 and 0<=tools<=600
        return 'solver_turns'
    return reason_original(meter,rc,elapsed,events,tools,offline)

def validate():
    assert __debug__ and gate.SOLVER==ROLES
    p=read(B/'design.json')
    assert p['id']==sha(serial({k:v for k,v in p.items() if k!='id'}))==PLAN
    assert all(sha((B.parent/path).read_bytes())==v for path,v in p['sources'].items())
    assert p['turns'] is p['cap'] is p['batch_ceiling_cny'] is None
    assert (p['maxRequests'],p['maxTools'],p['seconds'],p['workers'],p['api_slots'])==(400,600,7200,8,4)
    saved=gate._plan
    gate._plan=p
    try:
        with tempfile.TemporaryDirectory(dir=D) as temp:
            for arm in p['arms']:
                job=dict(arm=arm,phase='smoke',task='offline',id='test',wall=7200)
                state=gate._state(7200)
                state.update(decisions=199,seen={1})
                audit=gate.Path(temp)/arm
                audit.mkdir()
                q=dict(number=2,role='solver',max_tokens=128,messages=[],tools=[])
                capped(job,audit,True,state,q)
                assert state['decisions']==200
                for i,role in enumerate(('semantic_planner','monitor','critic','compaction','advisor'),3):
                    capped(job,audit,True,state,dict(q,role=role,number=i))
                for role in sorted(ROLES):
                    try:capped(job,audit,True,state,dict(q,role=role,number=8))
                    except gate.Limit as e:assert str(e)=='solver_turns'
                    else:raise AssertionError('round 201 admitted')
                assert state['count']==0 and state['decisions']==200 and 8 not in state['seen']
                assert len(host.lines(audit/'host-ledger.jsonl'))==6
        meter=dict(solver=200,physical=230,limit='solver_turns',failed=False,offline=False)
        assert reason(meter,1,600,[],240,False)=='solver_turns'
        assert reason(dict(meter,solver=100,limit=None),0,100,[{'type':'final'}],25,False) is None
        for m in (dict(meter,solver=199),dict(meter,solver=201),dict(meter,failed=True)):
            try:reason(m,1,600,[],200,False)
            except AssertionError:continue
            raise RuntimeError('mismatched termination accepted')
    finally:gate._plan=saved
    return p

def handoff():
    lock=(D/'handoff.lock').open('a')
    fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
    plan=validate()
    cfg=dict(at=now(),parent=PLAN,turns=CAP,scope='active and pending only',roles=sorted(ROLES),
             prior_pid=PID,owner=os.getpid(),workers=plan['workers'],api_slots=plan['api_slots'],
             maxRequests=400,maxTools=600,seconds=7200,cap=None,batch_ceiling_cny=None,
             sources={p.name:sha(p.read_bytes()) for p in D.glob('*.py')})
    save(D/'policy.json',cfg)
    print(now(),'armed for existing queue',flush=True)
    while alive():
        if any((p/n).exists() for p in (B,B.parent) for n in ('USER-STOP','STOP','DRAIN','PAID_START_HOLD')):return
        time.sleep(3)
    if gate.held():return
    require_mini_off()
    s=read(B/'state.json')
    if s['pid']!=PID or s['phase']!='needs_review' or s.get('active')!=[]:return
    # Wait for the old controller to finish its last grades. No duplicate grading.
    grade_lock=(D/'grading.lock').open('a')
    fcntl.flock(grade_lock,fcntl.LOCK_EX)
    import settle
    if gate.held():return
    settle.handle(plan)
    if list(settle.pending()):raise RuntimeError('cutover grade needs review')
    fcntl.flock(grade_lock,fcntl.LOCK_UN)
    if gate.held():return
    assert read(B/'state.json')==s and cfg['sources']=={p.name:sha(p.read_bytes()) for p in D.glob('*.py')}
    gate._respond=capped
    host.end_reason=reason
    dispatch.plan,dispatch.mem=plan,None
    dispatch.carried={tuple(r['job']):r['score'] for r in plan['inherited']}
    todo=[j for j in plan['jobs'] if dispatch.inspect(j)[0] in ('grade','new')]
    if not todo:
        # Recalculate the official counts after external handoff grades, without a paid probe.
        handles=locks()
        assert read(B/'state.json')==s
        gate.initialize(plan)
        dispatch.dispatch()
        return
    # Resume only when the just-completed burst of cutoffs tripped the old error counter.
    events=host.lines(B/'activity.jsonl')
    previous=[r for r in events if r['event'] in ('failed','graded')][-3:]
    if len(previous)!=3 or any(x['event']!='failed' for x in previous):return
    if not any(any(dispatch.dest(x['job']).glob('attempt-*/turns200-stop.json')) for x in previous):return
    assert not gate.held()
    print(now(),'restoring capped queue',len(todo),flush=True)
    (B/'dispatch.pid').write_text(str(os.getpid())+'\n')
    sys.argv=[str(B/'dispatch.py'),'--run']
    runpy.run_path(str(B/'dispatch.py'),run_name='__main__')

if __name__=='__main__':
    os.umask(0o077)
    if sys.argv[1:]==['--test']:
        validate()
        print('all 3 arms: 199->200 permitted, 201 blocked, auxiliary roles excluded, limits verified. zero API requests')
    elif sys.argv[1:]==['--handoff']:handoff()
    else:raise SystemExit('use --test or --handoff')
