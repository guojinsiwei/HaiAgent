"""Apply the second explicit budget approval and resume only its held rows."""
from pathlib import Path
import json,os,signal,subprocess,sys,time
N=Path('/data/share/lizh639/kam-yz-engineering-rerun-20261029');P=N.parent
sys.path[:0]=[str(N),str(N/'SUZ')]
from dispatch import read,save,identity,live
from release_gate import verify
from python.shared_budget import SharedBudget
changes={'osworld/suz/4c26e3f3-3a14-4d86-b44a-d3cedebbb487':16,'webarena_verified/suz/127':16}
receiptpath=N/'history/budget-change-second.json'
assert not receiptpath.exists(),'Already applied; inspect existing receipt'
release=verify();before_dispatch=read(N/'dispatch-process.json');assert live(before_dispatch)
queue=read(N/'queue-state.json')
for key in ('23','70'):
    row=queue['rows'][key]
    assert row['stage']=='budget_held' and row['benchmark']+'/suz/'+row['task'] in changes
budget=SharedBudget({'path':str(N/'accounting/budget.sqlite'),'bucket':next(iter(changes)),'total_limit_cny':800,'bucket_limit_cny':8})
with budget.connect() as db:
    assert db.execute("select amount from limits where name='total'").fetchone()[0]==800
    prior={b:db.execute('select amount from limits where name=?',('bucket:'+b,)).fetchone()[0] for b in changes}
    assert set(prior.values())=={8}
    charges=db.execute('select count(*),sum(charge) from calls').fetchone()
    for b,cap in changes.items():db.execute('update limits set amount=? where name=?',(cap,'bucket:'+b))
    assert db.execute('select count(*),sum(charge) from calls').fetchone()==charges
budget.close()
overrides=read(N/'control/task-budget-overrides.json');overrides.update(changes)
save(N/'control/task-budget-overrides.json',overrides)
receipt={'time':time.time(),'explicit_user_authorization':True,'before':prior,'after':changes,'total_limit_cny':800,'charges_and_reservations_retained':True}
save(receiptpath,receipt)
# The dispatcher keeps queue state in memory. Restart only that process, then
# adopt its unchanged worker PIDs; never signal the workers or process group.
cmd=Path('/proc',str(before_dispatch['pid']),'cmdline').read_bytes().replace(b'\0',b' ').decode()
assert str(N/'dispatch.py') in cmd and live(before_dispatch)
os.kill(before_dispatch['pid'],signal.SIGTERM)
for _ in range(40):
    if not live(before_dispatch):break
    time.sleep(.25)
assert not live(before_dispatch),'Dispatcher still active; do not edit queue'
queue=read(N/'queue-state.json');workers={k:r for k,r in queue['rows'].items() if r['stage']=='running' and live(r)}
save(N/'history/queue-before-second-budget.json',queue)
for key in ('23','70'):
    row=queue['rows'][key];assert row['stage']=='budget_held'
    row.update(stage='pending',budget_resumed_at=time.time(),authorized_limit_cny=16)
save(N/'queue-state.json',queue)
save(N/'history/dispatcher-before-second-budget.json',before_dispatch)
py=P/'opencua-baseline-516-20261026/osworld-repair2/.venv/bin/python'
env=dict(os.environ,PATH=str(py.parent)+':'+os.environ.get('PATH',''),CUDA_VISIBLE_DEVICES='',NVIDIA_VISIBLE_DEVICES='void',OPENBLAS_NUM_THREADS='1',OMP_NUM_THREADS='1')
with (N/'logs/dispatch.log').open('a') as log:
    proc=subprocess.Popen([str(py),'-u',str(N/'dispatch.py')],cwd=N,env=env,stdout=log,stderr=log,start_new_session=True)
new={'pid':proc.pid,'start_ticks':identity(proc.pid),'started':time.time(),'release_sha256':release['release_sha256'],'selected':len(read(N/'rollout-plan.json')['selected'])}
save(N/'dispatch-process.json',new)
time.sleep(3);assert proc.poll() is None,'Dispatcher exited; inspect log'
receipt.update(dispatcher=new,workers_adopted=len(workers),resumed_jobs=[23,70],status=read(N/'status.json'))
save(receiptpath,receipt);print(json.dumps(receipt))
