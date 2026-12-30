"""One fresh continuation per ungraded interrupted slot from the 18:16 drop."""
from pathlib import Path
import sys, os, fcntl, concurrent.futures, threading, json
os.umask(0o077)
C=Path('/EXAMPLE_WORKSPACE/motivation-classics-20261220/v4d-controller-20261227')
D=C/'maintenance-1816'
sys.path.insert(0,str(C))
import run
from run import B,gate,backend,read,save,require,sha,serial,now,log,redact
import transport
allowed={'swe1':[('sympy__sympy-20438',3,'1e223a9b18b0066d106c864476d9e04c8f2f6baff7c8b77e7297e8155ed62ef0')],
         'tba':[('raman-fitting',4,'dd43686bb683246f02912d794eed3f27212830c399868544b4aecebcd4a30125'),
                ('d18139b_2',4,'f58f13b4d4c5b2550040ac23700c98a50ea2f6e048bbdaaf7d79190eebd0b120')]}
label=B.name.split('-')[1]
require(label in allowed and C==run.C and D.resolve()==D and Path(__file__).resolve().parent==D,'wrong scope')
lock=(D/(label+'.lock')).open('a')
fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
tba=read(B.parent/'v4d-tba-20261227/state.json')
require(not tba['waiting'] and not tba['running'] and tba['phase']=='needs_review','original TBA slots not free')
def check(pt,n,prior):
    out=B/'runs'/pt['id']/str(n)/'delta_v4'
    old=out/'attempt-01'
    job=read(old/'job.json')
    state=read(B/'state.json')
    slot=[pt['task'],n]
    require(slot in state['review'] and slot not in state['running'] and job['id']==prior and
        job['experiment']==state['plan']==plan['id'] and job['repeat']==n and job['point']==pt['id'] and
        job['task']==pt['task'] and job['phase']=='formal','wrong slot')
    require(not any(out.glob('attempt-*/official.json')) and not (out/'attempt-02').exists() and
        not (old/'solved.json').exists() and not (old/'audit/official.json').exists(),'finished or dispatched')
    require(read(old/'interruption.json')['trial']==prior and read(old/'meter.json')['failed'],'no interrupted trial')
    last=json.loads((old/'physical.jsonl').read_bytes().splitlines()[-1])
    require(last['trial']==prior and last['http']==200 and last['posted'] and last['unknown'] and
        last['error']=='The read operation timed out' and last['finished'].startswith('2026-12-27T10:20:0') and
        last['charge']==last['reserve'] and not last['done'],'different outage or unsettled accounting changed')
    return out/'attempt-02'
plan,points=backend.prepare(run.N,run.K)
proof=read(B/'verified.json')
require(proof['offline'] and proof['physical']==0 and proof['plan']==plan['id'] and proof['code']==run.code() and
        sha(serial(proof))==read(C/'approved.json')[B.name] and not gate.held() and not (C/'HOLD').exists(),'lock drift')
slots=[(next(p for p in points if p['task']==task),n,prior) for task,n,prior in allowed[label]]
for args in slots:check(*args)
gate._pool=threading.BoundedSemaphore(1)
transport.install(plan,False)
rt=transport.probe()
backend.setup(plan,False,proof)
print('checked',B.name,len(slots),rt['peer'],rt['fallback'],now(),flush=True)
if sys.argv[1:]==['--check']:sys.exit()
require(sys.argv[1:]==['--run'],'mode')
with (D/(label+'.started.json')).open('xb') as f:
    f.write(serial(dict(at=now(),pid=os.getpid(),deployment=sha(Path(__file__).read_bytes()),plan=plan['id'],worker_limit=len(slots),api_limit=1,
                        previous=allowed[label],route=rt,old_unknowns_preserved=True)))
def work(args):
    pt,n,prior=args
    out=check(*args)
    require(not gate.held(),'held')
    try:
        result=backend.execute(plan,pt,n,out)
        row=dict(at=now(),task=pt['task'],repeat=n,prior=prior,**result)
        print(row,flush=True)
        log(D/(label+'.jsonl'),row)
    except Exception as ex:
        log(D/(label+'.jsonl'),dict(at=now(),task=pt['task'],repeat=n,error=redact(str(ex))[:260]))
        raise
with concurrent.futures.ThreadPoolExecutor(len(slots)) as pool:
    list(pool.map(work,slots))
