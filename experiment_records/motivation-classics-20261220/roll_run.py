"""Run a counterbalanced set of real branches. A single writer owns the campaign."""
import collections, concurrent.futures as cf, fcntl, json, os, random, sys, threading, time, tempfile
from pathlib import Path
from wire import ROOT, read, save, log, sha, serial, now, redact, Fault
from roll_api import api,B,ARMS,CFG,temperature
from roll_seal import ITEMS,Fork,require,verified_grade,prefix_rows,reconstruct
from roll_solve import run_one,choose
import bank
from env_swe import docker
from evaluator.official import material

MEMORY_LOCK='e93dc1422270996e3edaba66f93aba524b2f375b68b6cd74c717b45cb38c7d49'
REPEATS=5
SIDES=8
TOTAL=100.
def prepare():
    require((ROOT/'plan.json').is_file() and sha(bank.SEAL.read_bytes())==MEMORY_LOCK,'missing prior plan')
    original=bank.mkplan()
    memories=bank.memories(original)
    lookup=read(bank.PAIRS)
    require(len(memories)==30 and not set(lookup.values()).intersection(memories),'leaky memory')
    cal=read(B/'preflight/fixed-upper/result.json')
    require(cal['cfg']==CFG and cal['success']==40 and cal['prior_shell']['success']==60,'wrong model')
    verified=read(B/'prepared-v2.json')
    cohort=read(B/'selection-v2.json')
    require(verified['selection']==sha(serial(cohort)) and
            all(sha((ROOT/k).read_bytes())==h for k,h in cohort['code'].items()),'selection drift')
    points=[]
    for row,pt in zip(verified['results'],cohort['candidates'],strict=True):
        require(row['id']==pt['prefix_sha256'][:16],'wrong checkpoint')
        if not row['accepted']:continue
        d=B/'points'/row['id']
        seed=read(d/'ready.json')
        require(all(seed[k]==pt[k] for k in ('prefix_sha256','task','cut','source','tools')),'wrong seed')
        t=pt['task']
        require(t in memories and material(ITEMS[t]) and seed['commit']==ITEMS[t]['commit'] and seed['base_image']==ITEMS[t]['image_id'],'environment changed')
        require(not seed['pre_score'],'solved before fork')
        require(sha((d/'prefix.json').read_bytes())==seed['prefix_hash'] and sha((d/'tmp.tar').read_bytes())==seed['tmp'],'prefix changed')
        require(reconstruct(ITEMS[t],pt,prefix_rows(pt))==read(d/'prefix.json')['history'],'history drift')
        points.append({**seed,**pt})
    require(len(points)>0 and len(set(p['history_hash'] for p in points))==len(points),'duplicate point')
    ids=[p['image']for p in points]
    require(docker(['image','inspect','-f','{{.Id}}',*ids]).stdout.decode().splitlines()==ids,'missing seed')
    frozen=read(ROOT/'delta-lock.json')['sources']
    require(len(frozen)==44 and all(sha((ROOT/'frozen'/k).read_bytes())==v for k,v in frozen.items()),'delta drift')
    keys=list(original['files'])+['roll_solve.py','roll_delta.mjs','roll_run.py','roll_api.py','roll_points.py','roll_seal.py','roll_report.py',
         'roll_calibration.py','ft_common.py','bank.py','delta_driver.mjs','delta-lock.json','evaluator/wheels/lock.json','evaluator/dependency-cache/lock.json']
    keys += [str(f.relative_to(ROOT)) for f in (ROOT/'evaluator').iterdir() if f.suffix in ('.sh','.py')]
    rng=random.Random(20261222)
    jobs=[]
    for rep in range(REPEATS):
        order=list(range(len(points)))
        rng.shuffle(order)
        for j,n in enumerate(order):
            arms=list(ARMS)
            random.Random(20261222+rep*300+j//3).shuffle(arms)
            jobs.extend([[points[n]['id'],rep,a] for a in arms[j%3:]+arms[:j%3]])
    require(len(set(map(tuple,jobs)))==len(points)*3*REPEATS,'duplicate jobs')
    design=dict(experiment=B.name,points=points,jobs=jobs,repeats=REPEATS,arms=list(ARMS),
        cfg=CFG,original=original['id'],sample_check=cal,transport=sha(api.DEEP.read_bytes()),
        selection=verified['selection'],sources={k:sha((ROOT/k).read_bytes()) for k in keys},
        rng=20261222,samples=3,turns=32,seconds=7200,max_tokens=4096,cap=50,workers=SIDES,api_slots=4,
        batch_ceiling_cny=TOTAL,temperature={a:temperature(a,0) for a in ARMS},memory_lock=MEMORY_LOCK,
        memory={t:dict(source=lookup[t],sha=sha(memories[t].encode()),source_empty=lookup[t].endswith(('-7277','-13757')))for t in memories},
        delta='Frozen 20261208 on mini + prefix replay, plan at boundary, prose requirement IDs. No DSH claims.',
        high='Fixed request T=1, no annealing. Uniform over up to three distinct parseable command strings per solver turn, without scoring or preview. Empty set: retain first format failure. Conditional entropy recorded. Temperature itself unverified.',
        rb='Frozen ReasoningBank top-one retrieved source, all its items, native mini injection.',
        primary='Blind semantic coding of early tool returns for different hypotheses and diagnostic discoveries on the same prefix. Equal task weight, repeated draws nested within point. Report repeated readings separately from failures.',
        secondary='Harbor official tests on working tree at explicit submission or horizon. Compare matched triplets only. Initial official score of changed seeds must be zero. Never pass grades back to agents.',
        budget='32 new solver rounds, incl format and controller refusals. Record all role calls including all samples, equal action horizon not equal token cost. No pre-fork command executed in any branch.')
    design['id']=sha(serial(design))
    return design,memories

def test(plan,memories):
    # Real prefix, protocol, actions and receipts. No provider requests. No benchmark grades.
    class Stub:
        def __init__(self,*args,**kwargs):self.spent=0
        def ask(self,msgs,t,i,role,limit):
            if role=='solver':
                return 'CHECK: read the base commit\n' + chr(96)*3+'bash\ngit rev-parse HEAD\n'+chr(96)*3
            if role=='semantic_planner':
                return json.dumps(dict(task_model=dict(problem='Check the issue',environment='Python',unknowns=[]),
                    new_routes=[dict(hypothesis='Check invariants',mechanism='trace impact',target='source',steps=['inspect','compare'],
                    progress_signal='new result',abandon_when='unchanged',evidence_ids=['E1'],
                    evaluation=dict(suitability=.8,disposition='retain',reason='observed',evidence_ids=['E1']))],
                    existing_evaluations={},reason='start here',evidence_ids=['E1']))
            return '{}'
    def trial(p):
        item=ITEMS[p['task']]
        with tempfile.TemporaryDirectory(dir=B) as tmp:
            for a in (ARMS if p==plan['points'][0] else ['delta']):
                d=Path(tmp)/a
                s=run_one(d,B/'points'/p['id'],p,a,0,{**plan,'turns':1},
                          memories[item['task']] if a=='rb' else '',Stub)
                ev=list(api.entries(d/'events.jsonl'))
                tools=[e for e in ev if e['type']=='tool']
                require(s['tools']==1 and tools[0]['output'].strip()==item['commit'] and not s['changed'],'unexpected replay or tool mismatch')
                if a=='delta':
                    require(any(x['event']=='roll_initial_plan' and x['accepted'] for e in ev for x in e.get('events',[])),'plan not accepted')
                if a=='high':require(any(e['type']=='draw' and e['unique']==1 for e in ev),'draw mismatch')
        print('offline pass',p['id'],p['task'],flush=True)
    with cf.ThreadPoolExecutor(4) as pool:list(pool.map(trial,plan['points']))
    save(B/'offline.json',dict(at=now(),verified=plan['id'],cases=len(plan['points']),paid=0))

def parent(j):
    pid,rep,a=j
    return B/'runs'/pid/str(rep)/a

def grade_one(d,record):
    require(read(d/'started.json')['plan']==record['plan'],'plan changed')
    patch=(d/'workspace.diff').read_bytes()
    require(sha(patch)==record['patch_sha'],'patch changed')
    try:
        grade=verified_grade(ITEMS[record['task']],patch.decode(),d/'grades')
        grade.update(arm=record['arm'],point=record['point'],repeat=record['repeat'],at=now(),plan=record['plan'],termination=record['status'])
        save(d/'official.json',grade)
        return grade['score']
    except Exception as e:
        save(d/'grade-error.json',dict(at=now(),reason=redact(e)))
        raise

def launch(j,plan,points,mem):
    pid,rep,arm=j
    point=points[pid]
    for n in (1,2):
        d=parent(j)/f'attempt-{n:02d}'
        if (d/'official.json').exists():return read(d/'official.json')['score']
        if (d/'solved.json').exists():return grade_one(d,read(d/'solved.json'))
        if (d/'failed.json').exists():continue
        require(not d.exists(),'attempt not resolved')
        require(not api.held(),'paused')
        try:
            rec=run_one(d,B/'points'/pid,point,arm,rep,plan,mem[point['task']] if arm=='rb' else '',api.Client)
        except Exception as e:
            save(d/'failed.json',dict(at=now(),error=redact(e),kind=type(e).__name__))
            if api.held() or n==2 or not isinstance(e,(Fault,TimeoutError,ConnectionError)):raise
            time.sleep(12)
            continue
        return grade_one(d,rec)
    raise Fault('attempts exhausted')

def supervise(plan,mem):
    points={p['id']:p for p in plan['points']}
    # Carry forward all attempts, including unaccounted connections, for the experiment-level stop.
    payments={}
    for f in B.rglob('physical.jsonl'):
        for r in api.entries(f):payments[r['uid']]=r.get('charge',r['reserve'])
    balance=[sum(payments.values())]
    mutex=threading.Lock()
    send=api.deep.call
    def checked(folder,meta,cfg,msg,deadline):
        a,b,_=api.deep.pricing(cfg)
        reserve=(max(len(serial(msg))+8192,128000)*a+msg['max_tokens']*b)*2/1e6
        with mutex:
            if balance[0]+reserve>TOTAL:
                api.pause('batch cost estimate reached');raise Fault('paused')
            balance[0]+=reserve
        result,r=send(folder,meta,cfg,msg,deadline)
        with mutex:
            balance[0]+=r['charge']-reserve
            if r.get('http')==429:api.pause('HTTP 429 - inspect quota before more requests')
        return result,r
    api.deep.call=checked
    queue=collections.deque(j for j in plan['jobs'] if not any(parent(j).glob('attempt-*/official.json')))
    active={}; finished=len(plan['jobs'])-len(queue);failed=0
    def snapshot(state):
        save(B/'state.json',dict(at=now(),pid=os.getpid(),phase=state,plan=plan['id'],active=list(active.values()),pending=len(queue),
                                scored=finished,failed=failed,accounted_bound_cny=balance[0]))
    api.route_check()
    recent=collections.deque(maxlen=6)
    with cf.ThreadPoolExecutor(SIDES) as pool:
        while True:
            while queue and not api.held() and len(active)<SIDES:
                j=queue.popleft()
                active[pool.submit(launch,j,plan,points,mem)]=j
            if not active:break
            snapshot('running' if not api.held() else 'holding')
            for f in cf.wait(active,timeout=12,return_when=cf.FIRST_COMPLETED).done:
                j=active.pop(f)
                e=f.exception()
                row=dict(at=now(),job=j,error=redact(e) if e else None,score=None if e else f.result())
                if e:failed+=1
                else:finished+=1
                recent.append(not e)
                log(B/'activity.jsonl',row);print(row,flush=True)
                if len(recent)==6 and not any(recent):api.pause('six engineering failures')
    snapshot('paused' if api.held() else ('review' if failed else 'complete'))
    if not api.held() and finished:
        from roll_report import summarize
        save(B/'summary.json',summarize(B,blind=True))

if __name__=='__main__':
    os.umask(0o077)
    lock=(B/'campaign.lock').open('a')
    fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
    plan,mem=prepare()
    print(plan['id'],len(plan['points']),len({p['task']for p in plan['points']}),len(plan['jobs']),flush=True)
    if sys.argv[1:]==['--test']:test(plan,mem)
    elif sys.argv[1:]==['--run']:
        require(not api.held() and read(B/'offline.json')['verified']==plan['id'],'offline or safety check failed')
        if not (B/'design.json').exists():save(B/'design.json',plan)
        require(read(B/'design.json')==plan,'design drift')
        log(B/'launch.jsonl',dict(at=now(),pid=os.getpid(),plan=plan['id']))
        supervise(plan,mem)
    else:raise SystemExit('use --test or --run')
