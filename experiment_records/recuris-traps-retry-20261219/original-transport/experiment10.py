"""Reproducible full-task comparisons on surf3, with task-specific official scoring."""
import os,sys,time,traceback,subprocess,fcntl
from collections import Counter,defaultdict
from concurrent.futures import ThreadPoolExecutor,wait,FIRST_COMPLETED
from pathlib import Path
from boot10 import setup,route
import engine,train
from engine import ROOT,read,save,digest,check,host
from build10 import fp,NATIVE,R9
from design10 import locked,hashfiles,generate_round
from generate10 import fingerprint
from diagnostics10 import summarize
from selection10 import select,report

# First four SWE tasks previously produced opposite outcomes in paired runs.
# Two more probe an observed search miss and a long sequence of repeated reads.
SWE=[['pydantic__pydantic-5529','iterative__dvc-3891','python__mypy-13489'],
     ['modin-project__modin-7152','dask__dask-7688','pydantic__pydantic-8500']]
APP=[['76f2c72_1','afc0fce_2','22cc237_2'],['b0a8eae_1','6104387_2','6ea6792_1']]
HELD=['bokeh__bokeh-13318','getmoto__moto-4886','bokeh__bokeh-12867','getmoto__moto-7167']
def plan():
    available=train.available(train.pool())
    index={r['id']:r for r in available}
    def interleave(xs,ys):
        return [index[k] for a,b in zip(xs,ys,strict=True) for k in ('swegym:'+a,'appworld:'+b)]
    batches=[interleave(*ab) for ab in zip(SWE,APP,strict=True)]
    apps=[r['task'] for r in available if r['split']=='validation' and r['benchmark']=='appworld'][:4]
    val=interleave(HELD,apps)
    training=sum(batches,[])
    check(len({r['id'] for r in training+val})==20 and all(r['split']=='train' for r in training)
          and all(r['split']=='validation' for r in val),'invalid split')
    check(not {r['group'] for r in val}&{r['group'] for r in training},'group leakage')
    for img in {r['image_id'] for r in training+val}:check(host.image_id(img)==img,'image absent')
    return dict(g1=batches[0],g2=batches[1],validation=val)

def signature():
    ext=[p for p in (ROOT/'finish').glob('*') if p.suffix in ('.py','.mjs')]
    return digest([train.inputs(),hashfiles(ext),fp(ROOT/'native'),fp(ROOT/'frozen_delta')])
def config():
    check(ROOT==Path.cwd() and fp(ROOT/'native')==NATIVE and fp(ROOT/'frozen_delta')==engine.SOURCE,'code')
    gen=read('generation-1.json')
    check(gen['intent']['study']==digest(read('design-lock.json')),'generation identity')
    return dict(name=ROOT.name,source=signature(),baseline=NATIVE,candidate=engine.SOURCE,
        first_generation=digest(gen),plan=plan(),metric='official_binary_only',max_jobs=62,
        model='gpt-6.2-sol',effort='low',peer=engine.gate.PEER,endpoint=engine.gate.ENDPOINT,
        wall=7200,max_requests=400,max_tools=600,limit_cny=50,workers=8,api_slots=4)

def cases(cfg,phase,programs):
    # A true replicate has an independent sandbox, budget, ledger and experiment ID.
    entries=[]
    for i,row in enumerate(cfg['plan'][phase]):
        labels=list(programs)
        off=i%len(labels)
        labels=labels[off:]+labels[:off]
        if phase!='validation' and i in (0,1):labels.append('repeat_native')
        for label in labels:
            program=programs.get(label)
            f=fingerprint(program)
            policy={'workflow':{'rules':program['rules']} if program else None}
            exp=digest([cfg,phase,row['id'],label,f])
            entries.append(dict(phase=phase,row=row,label=label,behavior=f,policy=policy,experiment=exp,job=exp[:20]))
    check(len({e['job'] for e in entries})==len(entries),'duplicate')
    return entries

def verify(c,z):
    directory=ROOT/'runs'/c['job']
    check(read(directory/'assignment.json')==c and z['task']==c['row']['id'] and z['job']==c['job']
          and z['experiment']==c['experiment'],'job binding')
    if z['status']=='scored':
        a=directory/'parent/audit'
        proof=read(a/'pair-identity.json')
        job=engine.make(c['row'],'parent',c['experiment'],c['policy'])
        official=read(a/'official.json')
        check(proof['source']==job['source'] and proof['policyId']==job['policyId'] and
              proof['experiment']==job['experiment'] and read(a.parent/'job.json')==job,'identity')
        check(official['id']==z['task'] and official['score']==z['score'] in (0,1)
              and read(a.parent/'result.json')['environment']==z['environment'],'official grade')
    return z

def run_one(c):
    d=ROOT/'runs'/c['job']
    if d.exists():return verify(c,read(d/'outcome.json'))
    d.mkdir()
    save(d/'assignment.json',c)
    r=c['row'];a=d/'parent/audit'
    result=dict(job=c['job'],task=r['id'],label=c['label'],experiment=c['experiment'])
    try:
        b=engine.solve(r,'parent',c['experiment'],c['policy'],d)
        result.update(status='scored',score=b['score'],environment=b['environment'],versions=b['versions'])
        verify(c,result)
    except Exception as err:
        (d/'failure.log').write_text(traceback.format_exc())
        stop=read(a/'provider-stop.json') if (a/'provider-stop.json').exists() else {}
        result=dict(job=c['job'],task=r['id'],label=c['label'],experiment=c['experiment'],
            status='error',reason=stop.get('reason') or type(err).__name__,official_present=(a/'official.json').exists())
    save(d/'outcome.json',result)
    print('END',c['phase'],r['id'],c['label'],result.get('score',result.get('reason')),flush=True)
    return result

def blocked():
    return any(Path(k).exists() for k in ('HOLD','STOP','USER-STOP'))
def batch(cfg,phase,programs):
    todo=locked(phase+'-cases.json',cases(cfg,phase,programs))
    pending=[];done={};active={}
    for c in todo:
        d=ROOT/'runs'/c['job']
        if d.exists():done[c['job']]=verify(c,read(d/'outcome.json'))
        else:pending.append(c)
    if pending:save(phase+'-route.json',route())
    with ThreadPoolExecutor(cfg['workers']) as pool:
        while pending or active:
            for f in list(active):
                if f.done():done[active.pop(f)]=f.result()
            failures=Counter(v.get('reason') for v in done.values() if v['status']=='error')
            if not blocked() and (max(failures.values(),default=0)>=3 or any(
               t in str(err) for err in failures for t in ('401','403','quota','balance','route_mismatch'))):
                save('HOLD',dict(phase=phase,errors=failures))
            if pending and not blocked():
                check(signature()==cfg['source'] and read('campaign.json')==cfg,'source drift')
            while pending and len(active)<cfg['workers'] and not blocked():
                c=pending.pop(0)
                active[pool.submit(run_one,c)]=c['job']
            save('progress.json',dict(phase=phase,time=time.time(),active=list(active.values()),
                 waiting=[c['job'] for c in pending],finished=len(done),errors=failures,
                 status='held' if blocked() else 'running' if active else 'scored'))
            if not active:break
            wait(active,timeout=6,return_when=FIRST_COMPLETED)
    check(not blocked() and len(done)==len(todo),'batch interrupted')
    table={}
    for c in todo:
        row=c['row'];item=table.setdefault(row['id'],dict(task=row['id'],split=row['split'],
            domain=row['benchmark'],cases={}))
        item['cases'][c['label']]=done[c['job']]
    return locked(phase+'-results.json',list(table.values()))
