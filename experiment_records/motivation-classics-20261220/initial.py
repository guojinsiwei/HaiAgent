from solver import *
import fcntl,concurrent.futures as cf
LOCK=ROOT/'plan.json'
RUNS=ROOT/'runs'
def keyfiles():
    codes=['initial.py','wire.py','route.py','induction.py','env_swe.py','solver.py','data/tasks.json','validate/checked.json','validate/dispersion/results.json',
            'mini/bridge.py','mini/agent.json','mini/upstream/default.py','mini/upstream/protocols.py']
    return {p:sha((ROOT/p).read_bytes()) for p in codes}
def mkplan():
    files=keyfiles()
    if LOCK.exists():
        p=read(LOCK)
        assert p['files']==files
        assert p['id']==sha(serial({k:v for k,v in p.items() if k!='id'}))
        return p
    allitems=read(ROOT/'data/tasks.json')
    t=[i['task'] for i in allitems if i['role']=='target']
    s=[i['task'] for i in allitems if i['role']=='source']
    assert len(t)==30 and len(s)==6 and len(set(s+t))==36
    cfg=read(ROOT/'validate/checked.json')
    assert cfg['tmax']==1.2 and cfg['extra'].get('reasoning_effort')=='none'
    assert len(read(ROOT/'validate/dispersion/results.json'))==20
    assert temperature('ead',0)==1.2 and temperature('ead',10)==temperature('fixed',0)==temperature('rb',0)==.3
    schedule=[temperature('ead',j) for j in range(11)]
    assert all(a>b for a,b in zip(schedule,schedule[1:]))
    # Set the order without using results, with paired temperature conditions and later RB.
    rand=random.Random(20261220);rand.shuffle(t)
    jobs=[('source',task) for task in s]
    for j,task in enumerate(t):
        for arm in (['fixed','ead'] if j%2==0 else ['ead','fixed']):jobs.append((arm,task))
    p=dict(created=now(),tasks=t,sources=s,primary=jobs,memory=[['rb',task] for task in t],
       files=files,config=cfg,schedule=schedule,policy=POLICY,concurrency=8,seed=20261220,
       design='full SWE-Verified; frozen external source set; equal budgets; fixed/EAD/ReasoningBank. No retry of completed trials.',
       probes='Secondary comparison at the common first prompt and the fixed-arm prefix after 5 calls, 4 total proposals per condition, none of the extra draws is executed or fed back.',
       memory_policy='one frozen semantic nearest source among six, LLM judge and up to 3 items per source before exposure to any test result')
    p['id']=sha(serial(p))
    save(LOCK,p)
    return p
def guard():
    os.umask(0o077)
    f=(ROOT/'dispatch.lock').open('a')
    fcntl.flock(f,fcntl.LOCK_EX|fcntl.LOCK_NB)
    return f
def paths(a,t):return sorted((RUNS/a/t).glob('attempt-*'))
def solved(a,t):return next((p for p in paths(a,t) if (p/'solved.json').exists()),None)
def dispatch(job,plan,mem='',retry=False):
    a,t=job
    item=next(x for x in read(ROOT/'data/tasks.json') if x['task']==t)
    if solved(a,t) or (ROOT/'HOLD').exists():return
    previous=paths(a,t)
    if previous and (not retry or not (previous[-1]/'failed.json').exists() or len(previous)>1):return
    path=RUNS/a/t/('attempt-%02d'%(len(previous)+1))
    try:return run(item,a,mem,path,plan)
    except Exception:return None
if __name__=='__main__':
    g=guard()
    p=mkplan()
    print(now(),os.getpid(),p['id'],p['schedule'],flush=True)
    with cf.ThreadPoolExecutor(8) as pool:
        list(pool.map(lambda job:dispatch(job,p),p['primary'][:8]))
    print('initial complete',now(),flush=True)

