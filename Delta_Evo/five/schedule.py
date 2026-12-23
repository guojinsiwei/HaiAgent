"""Single coordinator for five frozen manifests. Never redispatch a registered case."""
from five import *
import fcntl,traceback
from concurrent.futures import wait,FIRST_COMPLETED
from collections import Counter
def pin(b):
    p=read('plans/'+b+'.json')
    cfg=p['cfg']
    check(p['pin']==digest([cfg,p['jobs']]) and p['checks'] and cfg['binding']==B and cfg['model']==MODEL
          and cfg['peer']==gate.PEER and cfg['endpoint']==gate.ENDPOINT and
          cfg['wall']==(3000 if b=='swepro' else 7200),'manifest')
    items,a=prepare(b)
    check(len(items)==len({r['id'] for r in items})==6 and all(r['benchmark']==b for r in items)
          and items==cfg['plan']['validation'] and cfg['adapter']==a and
          p['jobs']==ex.cases(cfg,'validation',ARMS),'materials drift')
    for r in items:rows[r['id']]=r
    locked(ROOT/'plans'/(b+'.accepted'),{'digest':p['pin'],'adapter':a})
    return p['jobs']
def run():
    ingress=init()
    proof=read('model-check/proposal-001/result.json')['audit']
    check(proof['ok'] and proof['requests']==1 and proof['versions'][0]['returned']==MODEL,'probe')
    cfg=dict(binding=B,source=ex.signature(),model=MODEL,workers=8,api_slots=4,
             max_jobs=60,peer=gate.PEER,endpoint=gate.ENDPOINT,effort='low',metric='official_binary_only',
             ops={p.name:sha(p) for p in (ROOT/'ops').glob('*') if p.suffix in ('.mjs','.py')})
    locked('campaign.json',cfg)
    save('last-route.json',ingress)
    done={};waiting={};active={};excluded={};registered={}
    print('START',os.getpid(),time.time(),MODEL,flush=True)
    with ThreadPoolExecutor(8) as pool:
        while True:
            for f in list(active):
                if f.done():done[active.pop(f)['job']]=f.result()
            for b in DOM:
                if b in registered or b in excluded or not Path('plans/'+b+'.ready').is_file():continue
                try:
                    jobs=pin(b)
                    registered[b]=jobs
                    waiting[b]=[]
                    for c in jobs:
                        d=ROOT/'runs'/c['job']
                        if not d.exists():waiting[b].append(c)
                        elif (d/'outcome.json').is_file():done[c['job']]=ex.verify(c,read(d/'outcome.json'))
                        else:raise ValueError('previous job still open: '+c['job'])
                    print('ACCEPTED',b,len(jobs),flush=True)
                except Exception:
                    excluded[b]=traceback.format_exc()
                    waiting.pop(b,None)
                    save('logs/'+b+'-issue.json',dict(reason=excluded[b]))
                    print('HELD',b,excluded[b][-220:],flush=True)
            bad=[z for z in done.values() if z['status']=='error']
            if any(any(k in str(z['reason']) for k in ('401','403','quota','balance','route_mismatch','model_mismatch')) for z in bad) and not ex.blocked():
                save('HOLD',dict(reason='provider',jobs=[z['job'] for z in bad]))
            stalled={b for b in DOM if sum(z['task'].startswith(b+':') for z in bad)>=2}
            ready=[b for b,q in waiting.items() if q and b not in stalled]
            if ready and len(active)<8 and not ex.blocked():
                check(ex.signature()==cfg['source'] and cfg==read('campaign.json'),'source changed')
                route()
                while ready and len(active)<8 and not ex.blocked():
                    b=max(ready,key=lambda v:len(waiting[v]))
                    q=waiting[b]
                    n=min(len(q),8-len(active),2)
                    for _ in range(n):
                        c=q.pop(0)
                        active[pool.submit(ex.run_one,c)]=c
                    if not q:ready.remove(b)
            complete=len(done)==60
            idle=not active and (ex.blocked() or len(registered)+len(excluded)==5)
            state=dict(status='complete' if complete and not bad else 'needs_inspection' if idle else 'running',
                       pid=os.getpid(),time=time.time(),active=[c['job'] for c in active.values()],
                       waiting=[c['job'] for q in waiting.values() for c in q],accepted=list(registered),
                       unregistered=[b for b in DOM if b not in registered],finished=len(done),
                       errors=bad,paused=sorted(stalled|set(excluded)))
            save('progress.json',state)
            if complete or idle:break
            if active:wait(active,timeout=5,return_when=FIRST_COMPLETED)
            else:time.sleep(5)
    print('END',state,flush=True)
if __name__=='__main__':
    with open('five.lock','a') as f:
        fcntl.flock(f,fcntl.LOCK_EX|fcntl.LOCK_NB)
        try:run()
        except Exception:
            save('logs/stopped-'+str(time.time_ns())+'.json',dict(reason=traceback.format_exc()))
            raise
