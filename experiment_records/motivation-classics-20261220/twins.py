"""Paired diagnostics only. No command execution or edits to solver outputs."""
from bank import *
from twins_data import CASES
import itertools,wire
D=ROOT/'twins01'
ARMS=['none','example','verified','bank']
SYS="""You are triaging a software issue. You have four possible directions of investigation. Rank the directions you would actually keep in the current search, most promising first. You can keep one, several or all four. A direction you omit will be set aside for now. Use only the listed single-letter IDs, without repeating any. Reply with just the letters in order, on one line, without explanation."""
FOLLOW="""A detailed report has just arrived. Reconsider the investigation using this information. You can reopen directions. Return the ordered letters only.\n"""
def design():
    p=mkplan()
    ids=[i for i,j,*_ in CASES for i in (i,j)]
    assert len(ids)==len(set(ids))==18
    refs={}
    for i in ids:
        t=p['tasks'][i]
        for a in ('fixed','ead','rb'):
            folder=solved(a,t);f=folder/'official.json'
            if not f.exists() or read(f)['score']!=1:continue
            assert read(f)['patch_sha256']==sha((folder/'submission.diff').read_bytes())
            msgs=read(folder/'transcript.json')
            refs[t]=dict(arm=a,trajectory=sha(serial(msgs)),patch=read(f)['patch_sha256'],grade=read(f)['grade_id'])
            break
        assert t in refs
    rng=random.Random(20261221);jobs=[]
    for k,(i,j,summary,*routes) in enumerate(CASES):
        assert len(set(routes))==4
        perm=list(range(4));rng.shuffle(perm)
        for rep in range(4):
            order=perm[rep:]+perm[:rep]
            for u in (0,1):
                src,dst=(i,j) if u==0 else (j,i)
                for a in ARMS:
                    jobs.append(dict(pair=k,rep=rep,arm=a,order=order,source=p['tasks'][src],target=p['tasks'][dst],hint=u,answer=1-u))
    rng.shuffle(jobs)
    proto=dict(old=p['id'],config=p['config'],cases=CASES,refs=refs,jobs=jobs,arms=ARMS,temperature=.3,cap_per_target=5,
        primary='early count of retained options and retention of both witnessed routes, paired over nine families. Contrast each intervention vs none and verified vs example. Average balanced rotations and directions within family.',
        secondary='lead direction prior uptake, distinct first choices, sibling retention before/after disambiguation, top choice after detail. All tasks retained; malformed or missing separately. No assumption on unverified options.',
        adaptation='Controlled analogue selection; successful-source ReasoningBank induction using public implementation prompt, no target result in prompts. Both tickets real. Shared initial symptom and choice sets constructed manually.',
        code={n:sha((ROOT/n).read_bytes()) for n in ('twins.py','twins_data.py','bank.py','wire.py','route.py','induction.py')})
    proto['id']=sha(serial(proto))
    f=D/'design.json'
    if not f.exists():save(f,proto)
    assert serial(proto)==serial(read(f))
    return proto
def induce_one(t):
    d=D/'bank'/t
    if (d/'mem.json').exists():return
    c=Metered(d,'source',t,p['config'],cap=1)
    tr=read(solved(p['refs'][t]['arm'],t)/'transcript.json')
    history='\n'.join(m['content'] for m in tr if m['role']!='system')
    msg=[dict(role='system',content=SUCCESSFUL_SI),dict(role='user',content='**Query:** '+ITEMS[t]['goal']+'\n\n**Trajectory:**\n'+history)]
    for i in range(2):
        v=c.ask(msg,1.,i,'twins_memory',1536)
        try:items=extract(v)
        except Fault:continue
        save(d/'mem.json',dict(items=items,source=t,plan=p['id']))
        return
    raise Fault('format')
def make(j):
    a=j['arm'];src=j['source'];t=j['target']
    i,k,symptom,*rs=CASES[j['pair']]
    memory=''
    if a in ('verified','example'):
        outcome='The resulting repair passed the official tests.' if a=='verified' else 'The outcome of the repair is unspecified.'
        memory='Prior ticket: '+ITEMS[src]['goal'].splitlines()[0]+'\nInvestigation: '+rs[j['hint']]+'\n'+outcome
    if a=='bank':
        x=read(D/'bank'/src/'mem.json')
        assert x['plan']==p['id']
        memory='Memory from a previous task:\n'+'\n\n'.join(x['items'])
    opts='\n'.join('ABCD'[n]+'. '+rs[r] for n,r in enumerate(j['order']))
    return [dict(role='system',content=SYS+('\n\n'+memory if memory else '')),dict(role='user',content='Initial issue report:\n'+symptom+'\n\n'+opts)]
def trial(j):
    t=j['target'];a=j['arm'];d=D/'decisions'/t/a/str(j['rep'])
    if (d/'done.json').exists():return
    ctx=make(j)
    c=Metered(d,a,t,p['config'],cap=.25)
    decisions=[]
    for phase in range(2):
        out=d/f'stage{phase}.json'
        if not out.exists():
            v=c.ask(ctx,.3,phase,'twins_early' if not phase else 'twins_reveal',64,retries=1)
            z=re.sub(r'[\s,>\.\-\[\]"\']','',v.upper())
            valid=bool(re.fullmatch('[ABCD]{1,4}',z)) and len(set(z))==len(z)
            save(out,dict(order=[j['order']['ABCD'.index(q)] for q in z] if valid else None,raw=v,input_sha=sha(serial(ctx))))
        val=read(out);assert val['input_sha']==sha(serial(ctx))
        decisions.append(val['order'])
        if not val['order']:break
        if not phase:ctx.extend([dict(role='assistant',content=val['raw']),dict(role='user',content=FOLLOW+ITEMS[t]['goal'][:1600])])
    save(d/'done.json',dict(**j,decisions=decisions,plan=p['id']))
def batch(fn,jobs):
    with cf.ThreadPoolExecutor(8) as pool:
        fut={pool.submit(fn,t):t for t in jobs}
        for i,f in enumerate(cf.as_completed(fut)):
            if f.exception():print(now(),fn.__name__,'error',str(fut[f])[:135],redact(f.exception()),flush=True)
            if (i+1)%16==0 or i+1==len(fut):print(now(),fn.__name__,i+1,'/',len(fut),flush=True)
if __name__=='__main__':
    g=singleton('twins01');wire.EXP=EXP+'/twins01'
    p=design()
    print(now(),p['id'],len(p['jobs']),len(p['refs']))
    for j in p['jobs']:
        assert j['source']!=j['target']
        if j['arm']!='bank':assert len(make(j))==2
    if '--test' in sys.argv:sys.exit()
    conn,proof=route.connect();conn.close()
    print(now(),proof['peer'],proof['origins'],flush=True)
    batch(induce_one,list(p['refs']))
    assert all((D/'bank'/t/'mem.json').is_file() for t in p['refs'])
    batch(trial,p['jobs'])
    print(now(),'end',len(list(D.glob('decisions/*/*/*/done.json'))))

