"""Concurrent, matched full solves and blind same-state proposals. No historical writes."""
from ft_common import *
import random
import subprocess
import sys
import shutil
import fcntl
import solver
import delta_solve
import ft_probes
from delta_common import ITEMS, mkplan, NODE
from evaluator.official import PARSER,material
from env_swe import grade,checked

F=B/'full'
P=B/'proposals'
G=threading.Semaphore(2)

def lock():
    B.mkdir(mode=0o700,exist_ok=True)
    fp=(B/'campaign.lock').open('a')
    fcntl.flock(fp,fcntl.LOCK_EX|fcntl.LOCK_NB)
    return fp

def prepare():
    original=mkplan()
    tasks=original['tasks']
    assert len(set(tasks))==len(tasks)==30 and original['policy']==solver.POLICY
    src=read(ROOT/'delta-lock.json')['sources']
    assert len(src)==44 and all(sha((ROOT/'frozen'/k).read_bytes())==v for k,v in src.items())
    assert (PARSER/'python/bin/python3').is_file()
    wheels=ROOT/'evaluator/wheels'
    assert all(sha((wheels/k).read_bytes())==v for k,v in read(wheels/'lock.json').items())
    assert all(material(checked(ITEMS[t])) for t in tasks)
    ids=[ITEMS[t]['image_id'] for t in tasks]
    output=subprocess.check_output(['docker','image','inspect','-f','{{.Id}}',*ids],text=True)
    assert output.splitlines()==ids and shutil.disk_usage(ROOT).free > 5*1024**3
    histories={t:{str(i):sha(serial(s)) for i,s in ft_probes.snapshot(t).items()} for t in tasks}
    assert all(set(v)=={'0','5'} for v in histories.values())
    for i in (0,5):
        assert bool(ft_probes._prefix(ft_probes.snapshot(tasks[0])[i])['request'])==(i==5)
    files=['ft_common.py','ft_run.py','ft_probes.py','delta_driver.mjs','delta_prefix.mjs','delta_solve.py',
           'delta-lock.json','delta_common.py','bank.py','delta_probes.py','probes.py','analyze.py',
           'evaluator/wheels/lock.json','evaluator/dependency-cache/lock.json']
    files.extend(str(k.relative_to(ROOT))for k in (ROOT/'evaluator').iterdir() if k.suffix in ('.py','.sh'))
    files.extend(original['files'].keys())
    hashes={k:sha((ROOT/k).read_bytes()) for k in files}
    # Balance arm order in blocks of four tasks, independent of any past scores.
    jobs=[]
    for j,t in enumerate(tasks):
        arms=list(ARMS)
        random.Random(20261221+j//4).shuffle(arms)
        k=j%4
        jobs.extend([[a,t] for a in arms[k:]+arms[:k]])
    probes=[[task,i,b] for task in tasks for b in range(4) for i in [5,0]]
    assert len(jobs)==len(set(map(tuple,jobs)))==120 and len(probes)==240
    plan=dict(experiment=B.name, base=original['id'],tasks=tasks,arms=ARMS,full_jobs=jobs,draws=probes,history_hashes=histories,
              policy=solver.POLICY,config=CFG,endpoint='https://'+wire.route.HOST+wire.CHAT,deep_transport=sha(DEEP.read_bytes()),
              node=subprocess.check_output([NODE,'--version'],text=True).strip(),files=hashes,
              temperatures={a:[temperature(a,i) for i in range(11)] for a in ARMS},
              delta='DELTA-20261208-5e342ae55aae', api_concurrency=8,
              primary='Matched official score (one solve per task and arm), known token totals incl. planner/retry and missing usage counts. No EAD or previous runs merged.',
              candidate='Separate four draws at initial and sixth step. Same archived prefix within task; one externally scheduled Delta plan at step six. Never execute the extra proposals. Blind diagnostic direction labels. Count invalid proposals separately.',
              execution='Actual tool and receipt labels, common first up to ten solver turns per task; sensitivity on matched tool counts without refusals. Full Delta planner runs naturally.',
              accounting='Request thinking disabled, retain server-reported reasoning tokens in full. No extra sampling for answer quality. Fresh environment and limits on confirmed engineering retry only.')
    plan['id']=sha(serial(plan))
    return plan

def freeze(plan):
    for d in (B,P):
        path=d/'design.json'
        if not path.exists():save(path,plan)
        if serial(read(path))!=serial(plan):raise Fault('campaign drift')
    solver.EXP=wire.EXP=B.name
    solver.temperature=temperature
    solver.Client=Client

def mark(plan,d,record):
    t=record['task']
    assert record['plan']==plan['id'] and record['arm']==d.parent.parent.name and t==d.parent.name
    with G:
        if (d/'official.json').exists():return
        patch=(d/'submission.diff').read_bytes() if record['status']=='Submitted' else b''
        assert sha(patch)==record['patch_sha']
        for i in range(2):
            out=d/'grades'/wire.uuid.uuid4().hex
            r=grade(ITEMS[t],patch.decode(),out)
            assert (r['task'],r['commit'],r['patch_sha256'])==(t,record['commit'],record['patch_sha'])
            r.update(at=now(),run=plan['id'],arm=record['arm'],submitted=record['status']=='Submitted')
            save(out/'receipt.json',r)
            print(now(),'grade',record['arm'],t,r['status'],r.get('score'),r.get('reason',''),flush=True)
            if r['status']=='graded' and type(r.get('score')) is int and r['score'] in (0,1):
                save(d/'official.json',r)
                return
            if 'patch' in str(r.get('reason','')).lower():break
        save(d/'grade-error.json',r)
        raise Fault('ungraded; preserved original submission')

def full(plan,job):
    a,t=job
    parent=F/a/t
    if any(parent.glob('attempt-*/official.json')):return
    for d in sorted(parent.glob('attempt-*')):
        if (d/'solved.json').exists():return mark(plan,d,read(d/'solved.json'))
        if not (d/'failed.json').exists():raise Fault('unresolved attempt')
    for n in (1,2):
        d=parent/f'attempt-{n:02}'
        if (d/'failed.json').exists():continue
        if held():raise Fault('held')
        try:
            if a=='delta':
                r=delta_solve.run(ITEMS[t],a,'',d,plan,client_cls=Client)
            else:
                r=solver.run(ITEMS[t],a,'',d,plan)
        except Exception as e:
            if n==2 or held() or not (d/'failed.json').exists():raise
            if not re.search('TLS|SSL|EOF|timed out|not completed|unexplained output|Connection|Remote end|HTTP 50[0234]|request is invalid|HTTP 429|usage',redact(e),re.I):raise
            time.sleep(10)
            continue
        return mark(plan,d,r)
    raise Fault('engineering retries exhausted')

def draw(job):
    t,ix,b=job
    def ask(d,a,task,msgs,temp,role):
        return Client(d,a,task,CFG,cap=1.40).ask(msgs,temp,ix,role,4096)
    ft_probes.run_draw(P,t,ix,b,ask,reuse=False)

def dispatch(plan):
    import collections
    groups={'full':collections.deque(j for j in plan['full_jobs'] if not any((F/j[0]/j[1]).glob('attempt-*/official.json'))),
            'proposals':collections.deque(j for j in plan['draws'] if not (P/j[0]/str(j[1])/str(j[2])/'done.json').exists())}
    active={}
    errors=collections.Counter()
    def record(phase):
        save(B/'state.json',dict(phase=phase,time=now(),pid=os.getpid(),design=plan['id'],
             queued={k:len(v) for k,v in groups.items()},active=list(active.values()),errors=errors))
    recent=collections.deque(maxlen=10)
    with cf.ThreadPoolExecutor(8) as pool:
        while True:
            while not held() and len(active)<8 and any(groups.values()):
                nprobe=sum(k=='proposals' for k,j in active.values())
                tag='proposals' if groups['proposals'] and (nprobe<2 or not groups['full']) else 'full'
                job=groups[tag].popleft()
                future=pool.submit(draw,job) if tag=='proposals' else pool.submit(full,plan,job)
                active[future]=[tag,job]
            if not active:break
            record('paused' if held() else 'running')
            for f in cf.wait(active,timeout=15,return_when=cf.FIRST_COMPLETED).done:
                tag,j=active.pop(f)
                err=f.exception()
                if err:errors[tag]+=1
                row=dict(time=now(),tag=tag,job=j,error=redact(err) if err else None)
                log(B/'activity.jsonl',row)
                if err:print(row,flush=True)
                recent.append(not err)
                if len(recent)==10 and not any(recent) and not held():pause('ten successive job failures')
            if not groups['proposals'] and not any(k=='proposals' for k,j in active.values()) and not (P/'blind.jsonl').exists():
                ft_probes.export_blind(P)
    print(now(),'blind draws',ft_probes.export_blind(P),flush=True)
    record('paused' if held() else 'review' if sum(errors.values()) else 'complete')

if __name__=='__main__':
    guard=lock()
    plan=prepare()
    print(now(),'offline',plan['id'],len(plan['tasks']),len(plan['full_jobs']),len(plan['draws']),flush=True)
    if sys.argv[1:]==['--test']:sys.exit(0)
    assert sys.argv[1:]==['--run'] and not held()
    receipt=read(B/'qualified.json')
    assert receipt['source']==plan['files']['ft_common.py'] and receipt['cfg']==CFG
    route_check()
    freeze(plan)
    log(B/'launch.jsonl',dict(at=now(),pid=os.getpid(),design=plan['id'],qualification=receipt))
    dispatch(plan)
