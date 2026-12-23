"""One bounded, exclusive continuation. Old workers and old records are never edited."""
from pathlib import Path
import fcntl,os,sys,time,subprocess,collections
HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parent))
import dispatch as d
from pinned import B,ROOT,locks,prepare,read,sha,save,now,require
from qualify import classify
import relay_sse
from preflight import gate,job
ID='98f6c694c2618a38fb88bfe247de62d0d0b553b6512d9470cd85e284ad109144'
original=d.inspect
def h(p):return sha(p.read_bytes())

def initialize():
    plan,mem=prepare()
    require(plan['id']==ID and plan==read(B/'design.json') and len(plan['jobs'])==150,'different campaign')
    proof=read(B/'offline-check.json')
    d.observations={x['point']:x['observations'] for x in proof['checks'] if x['arms']==plan['arms']}
    d.points={pt['id']:pt for pt in plan['points']}
    require(proof['verified']==ID and not proof['paid'] and set(d.observations)==set(d.points),'no preflight')
    d.plan,d.mem,d.carried=plan,mem,{}
    require(not plan['inherited'] and plan['workers']==8 and plan['api_slots']==4,'changed pool')
    return plan

def eligible(j):
    a=d.dest(j)/'attempt-01'
    expected=job(d.plan,j,'formal',1)
    if not a.exists() or sorted(a.parent.glob('attempt-*'))!=[a]:return None
    if read(a/'job.json')!=expected or a.is_symlink():return None
    r=classify(a,ID,expected['id'])
    if not r:return None
    require(read(a/'interruption.json')['job']==j,'interruption mismatch')
    return dict(r,job=j,original={n:h(a/n)for n in ('physical.jsonl','interruption.json','job.json','meter.json','audit/provider-stop.json')})

def inspect(j):
    proof=recovery.get(tuple(j))
    if proof is None:return original(j)
    p=d.dest(j)
    require(all(h(p/'attempt-01'/k)==v for k,v in proof['original'].items()),'interruption changed')
    a=p/'attempt-02'
    if not a.exists():
        require(eligible(j)==proof,'restart drift')
        return 'new',2
    require(not a.is_symlink() and read(a/'job.json')==job(d.plan,j,'formal',2) and len(list(p.glob('attempt-*')))==2,'slot drift')
    if (a/'official.json').exists():
        g=read(a/'official.json')
        require(g['plan']==ID and g['score'] in (0,1) and [g['point'],g['repeat'],g['arm']]==j
                and g['patch_sha256']==h(a/'workspace.diff'),'wrong grade')
        return 'graded',g['score']
    if (a/'solved.json').exists() and not (a/'assessment-error.json').exists():return 'grade',a
    return 'failed',None

def wait_for_original():
    while True:
        st=read(B/'state.json')
        require(st['plan']==ID and not gate.held(),'halted or foreign')
        if st['phase'] in ('complete','needs_review') and st.get('active')==[]:
            if not Path('/proc',str(st['pid'])).exists():return
        else:
            require(st['phase'] in ('running','draining') and st['pid']==1780306 and Path('/proc',str(st['pid'])).exists(),'manual review')
        time.sleep(8)

if __name__=='__main__':
    os.umask(0o077)
    guard=(HERE/'repair.lock').open('a')
    fcntl.flock(guard,fcntl.LOCK_EX|fcntl.LOCK_NB)
    require(B==HERE.parent and not gate.held() and not (HERE/'active.json').exists(),'not eligible')
    source={p.name:h(p)for p in HERE.glob('*.py')}
    require(source==read(HERE/'manifest.json'),'file drift')
    if sys.argv[1:]==['--check']:
        p=initialize()
        print('offline delayed 400 matches',[(j[0],j[2])for j in p['jobs']if eligible(j)])
        sys.exit()
    require(sys.argv[1:]==['--after-original'],'one continuation only')
    (HERE/'pid').write_text(str(os.getpid()))
    print(now(),'waiting for original dispatcher',flush=True)
    wait_for_original()
    handles=locks()
    st=read(B/'state.json')
    require(st['plan']==ID and st['phase'] in ('needs_review','complete') and st.get('active')==[]
            and not gate.held() and not Path('/proc',str(st['pid'])).exists(),'not drained')
    require(source=={p.name:h(p)for p in HERE.glob('*.py')},'patch changed')
    p=initialize()
    recovery={}
    oldgrades={}
    for j in p['jobs']:
        kind,val=original(j)
        if kind=='failed':
            e=eligible(j)
            if e:recovery[tuple(j)]=e
        if kind=='graded':oldgrades['/'.join(map(str,j))]=h(sorted(d.dest(j).glob('attempt-*'))[-1]/'official.json')
    containers=set(subprocess.check_output(['docker','ps','-a','--format','{{.Names}}'],text=True).splitlines())
    require(all(v['sandbox'] not in containers for v in recovery.values()),'sandbox still exists')
    d.inspect=inspect
    todo=collections.Counter(inspect(j)[0]for j in p['jobs'])
    print(now(),dict(todo),'from seed',len(recovery),flush=True)
    if not todo['new'] and not todo['grade']:sys.exit()
    gate.initialize(p)
    gate._client=relay_sse
    c,q=gate.wire.route.connect()
    c.close()
    require(q['peer']=='86.53.207.207' and not q['fallback'] and len(q['origins'])==2 and
            all(x['country']=='GB' and x['city']=='London' for x in q['origins']),'route drift')
    save(HERE/'active.json',dict(at=now(),pid=os.getpid(),plan=ID,prior=st,sources=source,
         old_grades=oldgrades,recover=list(recovery.values()),totals=todo,accounted_bound_cny=gate.spent()))
    try:
        (B/'dispatch.pid').write_text(str(os.getpid())+'\n')
        d.emit(event='relay_sse_recovery',recover=len(recovery),prior=st['pid'],pending=dict(todo))
        if d.provider_ready():
            require(prepare()[0]==p and not gate.held(),'deployment changed')
            d.dispatch()
        else:d.snapshot('paused',active=[])
    except Exception as e:
        d.snapshot('needs_review',error=d.redact(e)[:300])
        raise
