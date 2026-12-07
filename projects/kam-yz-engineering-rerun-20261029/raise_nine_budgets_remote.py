"""Apply the user's 9-task approval, preserve attempts, and resume fresh runs."""
from pathlib import Path
import fcntl,json,os,signal,subprocess,sys,time
P=Path('/data/share/lizh639');N=P/'kam-yz-engineering-rerun-20261029';C=P/'kam-yz-login-repair-20261030'
PY=P/'opencua-baseline-516-20261026/osworld-repair2/.venv/bin/python'
sys.path[:0]=[str(N),str(C/'SUZ')]
from dispatch import read,save,live,identity
from dispatch_v2 import verify_worker_ready
from python.shared_budget import SharedBudget
keys=['29','34','44','59','69','75','90','92','56']
receipt=N/'history/nine-budget-increase.json';assert not receipt.exists(),'Already applied; inspect receipt, do not repeat'
verify_worker_ready(N);verify_worker_ready(C)
jobs=read(N/'jobs.json');state=read(N/'queue-state.json');changes={};archives={}
roots=[P/n for n in ['kam-matched100-20261029','kam-repair-run-20261029','kam-stability-rollout-20261029',N.name,C.name]]
for key in keys:
    row=state['rows'][key];j=jobs[int(key)]
    assert row['stage']=='budget_held' and not live(row)
    assert (row['benchmark'],row['task'])==(j['benchmark'],j['task'])
    for root in roots:
        score=read(root/'environments'/j['benchmark']/'runs/suz'/j['task']/'result.json').get('official_score')
        assert not isinstance(score,(int,float)) or score<1,'Never rerun a passing task'
    bucket=j['benchmark']+'/suz/'+j['task'];changes[bucket]=16
    dest=C/'environments'/j['benchmark']/'runs/suz'/j['task']
    assert not dest.is_symlink() and dest.resolve().parent==(C/'environments'/j['benchmark']/'runs/suz').resolve()
    if dest.exists():
        assert row.get('release_root',str(N))==str(C)
        result=read(dest/'result.json');assert 'budget' in str(result.get('agent_status','')).lower()
        archive=C/'history/nine-budget-prior-attempts'/j['benchmark']/j['task'];assert not archive.exists()
        archives[key]=(dest,archive)
old=read(N/'dispatch-process.json');assert live(old)
cmd=Path('/proc',str(old['pid']),'cmdline').read_bytes().replace(b'\0',b' ').decode()
assert str(N/old.get('script','dispatch_v2.py')) in cmd
# Serialize the cap changes with the exact original accounting transaction lock.
budget=SharedBudget({'path':str(N/'accounting/budget.sqlite'),'bucket':next(iter(changes)),'total_limit_cny':800,'bucket_limit_cny':8})
with budget.connect() as db:
    before=dict(db.execute('select name,amount from limits'))
    assert before['total']==800 and all(before['bucket:'+b]==8 for b in changes)
    charges=db.execute('select count(*),sum(charge) from calls').fetchone()
    for bucket,cap in changes.items():db.execute('update limits set amount=? where name=?',(cap,'bucket:'+bucket))
    after=dict(db.execute('select name,amount from limits'))
    expected={**before,**{'bucket:'+b:cap for b,cap in changes.items()}}
    assert after==expected and db.execute('select count(*),sum(charge) from calls').fetchone()==charges
budget.close()
overrides=read(N/'control/task-budget-overrides.json');overrides.update(changes);save(N/'control/task-budget-overrides.json',overrides)
financial={'time':time.time(),'explicit_user_authorization':True,'approved_jobs':list(map(int,keys)),
    'before':{b:8 for b in changes},'after':changes,'total_limit_cny':800,'all_charges_and_reservations_retained':True}
save(N/'history/nine-budget-financial-change.json',financial)
# Stop only the dispatcher. Its already-running task process groups stay live.
assert live(old);os.kill(old['pid'],signal.SIGTERM)
for _ in range(40):
    if not live(old):break
    time.sleep(.25)
assert not live(old)
lock=(N/'dispatch.lock').open('a');fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
state=read(N/'queue-state.json');save(N/'history/queue-before-nine-budget-increase.json',state)
adopted={k:{'pid':r['pid'],'start_ticks':r['start_ticks']} for k,r in state['rows'].items() if r['stage']=='running' and live(r)}
routes={str(r['job']):r for r in read(N/'rollout-plan.json')['selected']}
supplemental={str(r['job']):r for r in read(N/'control/retry-routes.json').get('rows',[])};routes.update(supplemental)
archived=[]
for key in keys:
    row=state['rows'][key];j=jobs[int(key)];assert row['stage']=='budget_held'
    prior_root=Path(row.get('release_root',str(N)));prior=prior_root/'environments'/j['benchmark']/'runs/suz'/j['task']
    if key in archives:
        source,target=archives[key];target.parent.mkdir(parents=True,exist_ok=True);source.rename(target)
        prior=target;archived.append(str(target))
    assert not (C/'environments'/j['benchmark']/'runs/suz'/j['task']).exists()
    previous=dict(row);previous.pop('previous_attempts',None)
    history=list(row.get('previous_attempts',[]));history.append(previous)
    for field in ['pid','start_ticks','score','agent_status','result','finished','remaining_cny','required_reservation_cny']:
        row.pop(field,None)
    row.update(stage='pending',release_root=str(C),reason='budget_authorized_retry',authorized_limit_cny=16,
        budget_resumed_at=time.time(),previous_attempts=history)
    supplemental[key]={**routes[key],'prior_directory':str(prior),'release_root':str(C),'reason':'budget_authorized_retry','priority':-1}
save(N/'control/retry-routes.json',{'rows':list(supplemental.values()),'last_budget_authorization':financial})
save(N/'queue-state.json',state);save(N/'history/dispatcher-before-nine-budget-increase.json',old)
lock.close()
env=dict(os.environ,PATH=str(PY.parent)+':'+os.environ.get('PATH',''),CUDA_VISIBLE_DEVICES='',NVIDIA_VISIBLE_DEVICES='void',OPENBLAS_NUM_THREADS='1',OMP_NUM_THREADS='1')
with (N/'logs/dispatch.log').open('a') as log:
    proc=subprocess.Popen([str(PY),'-u',str(N/'dispatch_v2.py')],cwd=N,env=env,stdin=subprocess.DEVNULL,stdout=log,stderr=log,start_new_session=True)
launch={'pid':proc.pid,'start_ticks':identity(proc.pid),'started':time.time(),'script':'dispatch_v2.py','selected':len(state['rows']),
    'release_sha256':old['release_sha256']}
save(N/'dispatch-process.json',launch);time.sleep(5);assert proc.poll() is None,'Inspect dispatch.log; never relaunch blindly'
v={**financial,'dispatcher':launch,'workers_adopted':adopted,'archived_prior_attempts':archived,'status':read(N/'status.json')}
save(receipt,v);print(json.dumps(v))
