"""Resume only the SWE1 DNS interruption of the authorized 100-slot v4D2 cohort."""
import sys, os, fcntl, json, concurrent.futures as cf
from pathlib import Path
from contextlib import closing
os.umask(0o077)
C=Path('/EXAMPLE_WORKSPACE/motivation-classics-20261220/v4d2-controller-20261227')
D=C/'diagnostics'
sys.path.insert(0,str(C))
import run,transport
from run import B,gate,backend,read,save,require,sha,serial,now,log,redact
P='14b7c8d96900e1bd8151358ec859cd406c1e235536cf5626e787355ec1a9ce41'
retry={('sympy__sympy-20438',0):'fa115bcb0123e578062a029194e31b906b035c0fdd2d4b4b9494a087c83b8d36',
       ('pytest-dev__pytest-5840',1):'07456ac1a33d09d8cf339bb62db91d7f1c9067ff6aa57e5ff52744de794a8c95'}
require(run.C==C and B==C.parent/'v4d2-swe1-20261227' and Path(__file__).resolve().parent==D
        and (run.N,run.K)==(2,1) and sys.argv[1:] in (['check'],['resume']),'scope')
lock=(B/'campaign.lock').open('a')
fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
def clean():
    for d in (C,C.parent,B):
        for k in ('USER-STOP','STOP','HOLD','DRAIN','PAID_START_HOLD'):
            if (d,k)!=(B,'HOLD'):require(not (d/k).exists(),'external stop')
clean()
hold=B/'HOLD'
require(hold.resolve()==hold and sha(hold.read_bytes())=='868f3425f03eafe3d26bdf183916fae3dd1cc6d754c811918629c74d9727bcfd'
        and sha((B/'state.json').read_bytes())=='95544841064822a5a0075fe06ba2b9f52641de24a82c4200522c4c95612c40b8','state changed')
h=read(hold);s=read(B/'state.json');p=read(B/'backend-plan.json');proof=read(B/'verified.json')
require(h['reason']=='provider-unavailable' and h['error']=='Guangdong pin absent from official DNS chain'
        and h['plan']==s['plan']==p['id']==proof['plan']==P==read(B/'started.json')['plan']
        and proof['offline'] and proof['physical']==0 and proof['code']==run.code()
        and sha(serial(proof))==read(C/'approved.json')[B.name] and not s['running'] and
        {tuple(r) for r in s['review']}==set(retry) and s['waiting']==19 and s['graded']==4,'not DNS-only hold')
by_id={x['id']:x for x in p['points']}
queue=[];done=passed=0
for j in p['jobs']:
    pt=by_id[j['point']];n=j['repeat'];base=B/'runs'/pt['id']/str(n)/'delta_v4'
    slot=pt['task'],n
    require(base.resolve()==base,'link')
    if not base.exists():
        require(slot not in retry,'missing old attempt')
        queue.append((pt,n,base/'attempt-01'))
        continue
    old=base/'attempt-01'
    require(list(base.iterdir())==[old] and old.resolve()==old,'duplicate or unexpected folder')
    src=read(old/'job.json')
    require(src['experiment']==P and src['task']==slot[0] and src['repeat']==n and src['point']==pt['id'],'source mismatch')
    if slot in retry:
        # host.run writes a snapshot before it checks termination. Preserve both
        # interrupted worktrees verbatim. Neither is a submitted solution.
        partial={'sympy__sympy-20438':'698e33c1efe41e3f37e3a684e1e3c9cbf4e7e713e5e9a86869e746c42962ca59',
                 'pytest-dev__pytest-5840':'48fa241f607f6378724b84f894e596be238cf9c8f44f62bf7d885cedebf46b3f'}
        require(sha((old/'workspace.diff').read_bytes())==partial[pt['task']] and
            not any((old/k).exists() for k in ('solved.json','official.json','assessment-error.json','grades'))
            and read(old/'interruption.json')['trial']==src['id']==retry[slot] and read(old/'meter.json')['failed'],'not interrupted')
        calls=[json.loads(l) for l in (old/'physical.jsonl').read_bytes().splitlines()]
        last=calls[-1];pending={v['uid']:v for v in calls}
        require(all(v.get('event')!='start' and not v.get('unknown') for v in pending.values())
                and not last['posted'] and last['charge']==0 and last['error'] in (h['error'],'route unavailable'),'unsettled')
        queue.append((pt,n,base/'attempt-02'))
    else:
        g=read(old/'official.json')
        require(g['trial']==src['id'] and g['plan']==P and g['score'] in [0,1],'invalid grade')
        done+=1;passed+=g['score']
require((done,passed,len(queue))==(4,0,21),'coverage')
# Cold, zero-POST check using the very same DNS, origin and pinned TLS verifier.
route=transport.route
orig=route._dns_proof
try:
    route._dns_proof=transport._dns_check(orig)
    con,r=route.connect()
    with closing(con):
        require(r['peer']==transport.PIN==con.sock.getpeername()[0] and not r['fallback']
                and r['peer'] in r['dns']['answers'] and len(r['origins'])==2,'verification')
finally:route._dns_proof=orig
print(now(),'Cold route verification',r['peer'],r['tls'],'reviewed',len(retry),'queued',s['waiting'],flush=True)
if sys.argv[1]=='check':sys.exit(0)
clean()
backup=D/'swe1-dns-201958'
backup.mkdir(mode=0o700)
for k in ('state.json','HOLD','started.json'):
    (backup/k).write_bytes((B/k).read_bytes())
require(read(hold)==h and read(backup/'HOLD')==h and read(B/'state.json')==s,'race')
hold.rename(backup/'original-provider-hold')
try:
    plan,points=backend.prepare(run.N,run.K)
    require(plan==p and proof['seed_lock']==plan['seed_lock'] and proof['code']==run.code(),'plan drift')
    transport.install(plan,False)
    conn=transport.probe()
    backend.setup(plan,False,proof)
    require(not gate.held(),'new hold')
    save(backup/'resume.json',dict(at=now(),pid=os.getpid(),workers=run.N,api_slots=run.K,route=conn,
        old_spent=gate.spent(),plan=P,script=sha(Path(__file__).read_bytes()),retry=list(retry),unstarted=19))
except BaseException:
    if not hold.exists():os.link(backup/'original-provider-hold',hold)
    raise
live={};errors=[]
def update(phase):
    save(B/'state.json',dict(at=now(),plan=P,total=25,workers=run.N,api_slots=run.K,phase=phase,
         waiting=len(queue),running=[[x[0]['task'],x[1]] for x in live.values()],
         graded=done,passed=passed,review=errors,accounted_cny=gate.spent(),resume_pid=os.getpid()))
def work(pt,n,out):
    require(not out.exists() and not any(out.parent.glob('attempt-*/official.json')) and not gate.held(),'duplicate or held')
    return backend.execute(plan,pt,n,out)
print(now(),'Resuming sealed plan',P,flush=True)
with cf.ThreadPoolExecutor(run.N) as pool:
    while live or queue:
        while queue and len(live)<run.N and not gate.held():
            args=queue.pop(0)
            live[pool.submit(work,*args)]=args
        update('running')
        if not live:break
        for f in cf.wait(live,timeout=8,return_when=cf.FIRST_COMPLETED).done:
            pt,n,out=live.pop(f);row=dict(task=pt['task'],point=pt['id'],repeat=n,attempt=out.name,at=now())
            try:
                res=f.result();row.update(res);done+=1;passed+=res['score']
            except Exception as ex:
                errors.append([pt['task'],n]);row['error']=redact(str(ex))[:260]
            log(B/'events-v4d2.jsonl',row)
            print(row,flush=True)
        if len(errors)>=3 and done==4 and not gate.held():gate._halt('resume errors')
update('complete' if done==25 else 'needs_review')
