"""One handoff after the original queue drains. No in-flight profile changes."""
import fcntl, json, os, subprocess, sys, time, tempfile
from concurrent.futures import ThreadPoolExecutor, as_completed
from collections import Counter
from pathlib import Path
import after as old
from after import B, C, PLAN, PRIMARY, read, save, now, sha, log, require, ds, g, host, run
from infra_tb import serial
import route
T = C/'t12'
F = B/'DRAIN-NEW'
ARCH = T/'original-drain.json'
SCRIPT = Path(__file__).resolve()
NEW = dict(delta_v4=1.2, high=1.2, rb=.8)
STAMP = 1798107695.250248
def held():
    return g.held() or any((p/f).exists() for p in (C,C/'late',T) for f in ('STOP','DRAIN','HOLD','USER-STOP'))
def flag():
    require(F.exists()!=ARCH.exists(),'unexpected drain state')
    z=read(F if F.exists() else ARCH)
    require(z['plan']==PLAN and z['at']==STAMP and z['change']=='delta_v4_solver_1.2_only'
            and len(set(z['unstarted']))==len(z['unstarted'])==9,'drain mismatch')
    return z

def eligible(final):
    # Deliberately run the frozen audit in its own interpreter at the old temperatures.
    import late
    jobs,_=old.check_design()
    z=flag()
    require(not held() and F.exists() and not (B/'restarts').exists() and not old.ENTRY.exists()
            and not (C/'late/intent.json').exists(),'handoff conflict')
    pending={j['id'] for p,j in jobs if not (PRIMARY/j['id']).exists()}
    require(pending==set(z['unstarted']),'deferred list changed')
    state=old.scan(jobs)
    verified=late.audit(jobs)
    first=read(C/'waiting.json')['whitelist']
    allowed=[v for v in state['queue'] if v in first]+[r['proof'] for r in verified['ready']]
    unknown={r['job'] for r in state['unknown']}
    retry={r['id'] for r in allowed}
    require(not (retry & unknown or retry & pending) and len(retry)==len(allowed),'duplicate or unbilled attempt')
    if final:
        e=read(B/'end.json')
        require(read(B/'stage.json')['stage']=='complete' and e['plan']==PLAN and
                e['attempted']==e['graded']+e['engineering']==45-len(pending) and not state['counts'].get('active')
                and len(host.lines(B/'progress.jsonl'))==45 and
                Counter(x['outcome'] for x in host.lines(B/'progress.jsonl'))['deferred']==len(pending),'primary did not drain')
    queue=[]
    for p,j in jobs:
        key=j['id']
        if key in retry or key in pending:
            queue.append(dict(id=key,arm=j['arm'],repeat=j['repeat'],task=j['task'],
                              attempt=2 if key in retry else 1))
    return dict(parent=PLAN,queue=queue,approved=allowed,unknown=state['unknown'],
                manual=state['manual'],tests=verified['tests'],waiting=verified['wait_same_body'])
def audit(final):
    r=subprocess.run([sys.executable,'-B',str(SCRIPT),'final' if final else 'preview'],
        check=True,stdout=subprocess.PIPE,text=True,cwd=B)
    return json.loads(r.stdout.splitlines()[-1])

def prepare():
    require(B==Path.cwd()==Path('/EXAMPLE_WORKSPACE/motivation-classics-20261220/hard-fork-relay-20261224')
        and T.resolve()==T and not held(),'scope or stop')
    base=read(B/'design.json')
    require(base['id']==PLAN==read(B/'verified.json')['plan'] and base['temperature']==dict(delta_v4=1.,high=1.2,rb=.8)
        and base['auxiliary_temperature']==.3 and (base['model_slots'],base['workers'])==(4,8),'base')
    require(all(sha((B/n).read_bytes())==h for n,h in base['files'].items()),'original changed')
    files={}
    for n in ('worker.mjs','route.yml','conditions.mjs'):
        data=(B/n).read_bytes()
        if n=='conditions.mjs':
            needle=b"arm === 'rb' ? 0.8 : 1.0"
            require(data.count(needle)==1,'unexpected temperature function')
            data=data.replace(needle,b"arm === 'rb' ? 0.8 : 1.2")
        p=T/n
        if not p.exists() and sys.argv[1]=='check':
            with p.open('xb') as f:f.write(data)
        require(p.resolve()==p and p.read_bytes()==data,'new runtime drift')
        files[n]=sha(data)
    settings=dict(base['files'],**files)
    settings['care/temperature12.py']=sha(SCRIPT.read_bytes())
    settings['care/after.py']=sha((C/'after.py').read_bytes())
    settings['care/late.py']=sha((C/'late.py').read_bytes())
    # Reuse the real 1.2 tool check for this exact endpoint, model and request format.
    probe=ds.PREVIOUS/'preflight/physical.jsonl'
    require(sha(probe.read_bytes())==base['preflight_sha'] and any(
        r['event']=='ok' and r['role']=='tool_check' and r['temperature']==1.2 and r['toolnames']==['check']
        and not r['unknown'] and r.get('done') and r['requested']==r['returned']==g.CFG['model']
        and r['thinking']=='disabled' and not r.get('reasoning_present') and not r['route']['fallback']
        and r['route']['peer']=='offline-peer-10.invalid' for r in host.lines(probe)),'missing transport 1.2 proof')
    new={k:v for k,v in base.items() if k!='id'}
    new.update(parent=PLAN,temperature=NEW,files=settings,change='Delta v4 Solver 1.2 on new starts only',
               conditions_dir='care/t12',schedule_sha=sha((B/'schedule.json').read_bytes()))
    new['id']=sha(serial(new))
    # This process runs only the new profile. The parent on disk remains immutable.
    host.HERE=T
    g.TEMPS=host.TEMPS=g.client.TEMPS=ds.TEMPS=NEW.copy()
    ds.limit200.install()
    g.initialize(new)
    # Keep London fixed even if DNS later offers a different city. Preserve dual attestation.
    require(route.LONDON_PIN=='offline-peer-10.invalid' and route._peer is None,'unexpected route state')
    route._peer=route.LONDON_PIN
    return new

def make(t,new,smoke=False):
    k=t['id']
    j=next(v for v in read(B/'schedule.json') if v['id']==k)
    require(all(t[n]==j[n] for n in ('arm','task','repeat')) and j['experiment']==PLAN
            and j['attempt']==1 and j['phase']=='formal','outside schedule')
    return dict(j,experiment=new['id'],parent=PLAN,solver_temperature=NEW[j['arm']],
                attempt=t['attempt'],phase='smoke' if smoke else 'formal')
def verify(new,doc):
    test=0
    for arm in NEW:
        v=next(j for j in doc['queue'] if j['arm']==arm)
        j=make(v,new,True)
        with tempfile.TemporaryDirectory(dir=T) as tmp:
            d=Path(tmp)
            save(d/'solver-start.json',dict(monotonic=time.monotonic()))
            s=g._state(7200)
            for n,role in enumerate(('solver','semantic_planner','critic','monitor','compaction','advisor'),1):
                g._respond(j,d,True,s,dict(number=n,role=role,max_tokens=512,tools=[],messages=[]))
            got=[r['temperature'] for r in host.lines(d/'host-ledger.jsonl') if r['event']=='request']
            require(got==[NEW[arm]]+[.3]*5 and s['count']==s['spent']==0 and not (d/'physical.jsonl').exists(),'role test')
            test+=len(got)
    return test
def materialize(new,doc):
    points={p['id']:p for p in read(B/'targets.json')}
    memories={p['task']:read(B/'memory'/(p['task']+'.json')) for p in points.values()}
    require(len(points)==5 and len(set(v['id'] for v in doc['queue']))==len(doc['queue']),'invalid scope')
    approved={r['id']:r for r in doc['approved']}
    for item in doc['queue']:
        j=make(item,new)
        if item['attempt']==1:require(not (PRIMARY/j['id']).exists(),'newer attempt')
        else:
            d=PRIMARY/j['id']
            require(not (d/'audit/official.json').exists() and not (d/'solved.json').exists()
                    and read(d/'engineering.json')['error']==old.REASON and read(d/'audit/exit.json')['rc']==1
                    and sha((d/'physical.jsonl').read_bytes())==approved[j['id']]['ledger'],'changed job')
    return points,memories,approved

def finish_check(new):
    doc=audit(False)
    materialize(new,doc)
    n=verify(new,doc)
    require(doc['tests']>=9 and n==18 and not (T/'intent.json').exists(),'offline validation')
    save(T/'design.json',new)
    save(T/'checked.json',dict(at=now(),plan=new['id'],role_checks=n,preview=doc,flag=flag()))
    print('checked',new['id'],n,doc['tests'],Counter((v['arm'],v['attempt']) for v in doc['queue']),
          'unknown',len(doc['unknown']),flush=True)

def validate_files():
    require(not held() and not (T/'intent.json').exists() and not (B/'restarts').exists(),'conflict')
    saved=read(T/'checked.json')
    require(saved['flag']==flag() and saved['role_checks']==18 and F.exists(),'not checked')
    return saved

def handoff(new):
    data=validate_files()
    require(new==read(T/'design.json') and new['id']==data['plan'] and not (T/'waiting.json').exists(),'not admitted')
    save(T/'waiting.json',dict(at=now(),pid=os.getpid(),plan=new['id']))
    while not (B/'end.json').exists():
        validate_files()
        pid=read(B/'launched.json')['pid']
        require(Path('/proc',str(pid),'cwd').resolve()==B,'lost original process')
        time.sleep(15)
    with (B/'queue.lock').open('a') as x,(B/'campaign.lock').open('a') as y,(C/'handoff.lock').open('a') as a,(C/'late/lock').open('a') as b:
        for f in (x,y,a,b):fcntl.flock(f,fcntl.LOCK_EX)
        validate_files()
        require(new==read(T/'design.json') and new['files']['care/temperature12.py']==sha(SCRIPT.read_bytes()),'code drift')
        doc=audit(True)
        require({v['id'] for v in doc['queue']} >= {v['id'] for v in data['preview']['queue']},'missing candidates')
        points,memories,approved=materialize(new,doc)
        proof=run.verify_peer()
        validate_files()
        save(T/'intent.json',dict(at=now(),plan=new['id'],pid=os.getpid(),route=proof,**doc))
        F.rename(ARCH)
        def execute(item):
            if held() or F.exists():return 'held'
            j=make(item,new)
            d=PRIMARY/j['id']
            require(not (d/'audit/official.json').exists() and not (d/'solved.json').exists(),'already solved')
            require((item['attempt']==2 and d.exists() and sha((d/'physical.jsonl').read_bytes())==approved[j['id']]['ledger'])
                    or (item['attempt']==1 and not d.exists()),'original evidence changed')
            return ds.execute(B/'restarts'/('%02d'%item['attempt']),points[j['point']],j,memories)
        with ThreadPoolExecutor(max_workers=new['workers']) as pool:
            fs={pool.submit(execute,v):v for v in doc['queue']}
            for f in as_completed(fs):
                r=f.result()
                log(T/'progress.jsonl',dict(at=now(),outcome=r if isinstance(r,str) else r['score'],**fs[f]))
        save(T/'end.json',dict(at=now(),plan=new['id'],attempted=len(fs)))
def node_test():
    s=(T/'conditions.mjs').read_text()
    part=s[s.index('export const variants'):s.index('export function condition(')]
    code="import assert from 'node:assert/strict';\n"+part+"\nconst expected="+json.dumps(NEW)+";\n"
    code+="for (const [arm,t] of Object.entries(expected)) { for (const r of solver) assert.equal(temperature(arm,r),t); for (const r of ['semantic_planner','critic','compaction','advisor','monitor']) assert.equal(temperature(arm,r),0.3); }"
    subprocess.run([os.environ['DELTA_NODE'],'--input-type=module','-e',code],check=True)
if __name__=='__main__':
    os.umask(0o077)
    mode=sys.argv[1]
    if mode in ('preview','final'):
        print(json.dumps(eligible(mode=='final')))
    else:
        T.mkdir(exist_ok=True)
        with (T/'handoff.lock').open('a') as lk:
            fcntl.flock(lk,fcntl.LOCK_EX|fcntl.LOCK_NB)
            new=prepare()
            node_test()
            if mode=='check':
                finish_check(new)
                print('TLS',run.verify_peer()['peer'],flush=True)
            elif mode=='wait':handoff(new)
            else:raise SystemExit('check|wait')
