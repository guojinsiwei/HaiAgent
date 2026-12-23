"""Handoff only eligible, never-started jobs, keep the original experiment IDs."""
import os,sys,time,json,fcntl,hashlib,tempfile,threading
from pathlib import Path as P
from concurrent.futures import ThreadPoolExecutor,wait,FIRST_COMPLETED
ROOT=P(__file__).resolve().parent
B=ROOT.parent
name=sys.argv[1]
D=B/{'repair':'paired-five25-repair-20261218','v2':'v2-fixed-five25-sol-20261218'}[name]
L=D/'five'
os.umask(0o077)
assert __debug__ and P.cwd()==L
sys.path.insert(0,str(D))
import lane
from lane import gate,read,sha,save
mark='transfer:five25-api16-20261218'
def allowed():
    if not (D/'HOLD').is_file() or (D/'HOLD').read_text()!=mark:return False
    for d in (D,L,lane.old,ROOT):
        if any((d/k).exists() for k in ('STOP','USER-STOP','PAID_START_HOLD','HOLD') if d!=D or k!='HOLD'):return False
    return True
def live_prior():
    return [k for k in prior if not (L/'runs'/k/'outcome.json').exists()]
def reserve():return min(4,len(live_prior()))
def inspect_jobs():
    locked=read(L/'checked.json')
    assert all(sha(P(p))==h for p,h in locked['files'].items())
    assert lane.jobs()==locked['jobs']
    if name=='repair':
        par=lane.O
        a=read(par/'progress.json')
        assert a['held'] and not a['active'] and (par/'HOLD').read_text()=='handoff to '+str(L)
        items=lane.choose(locked,read(par/'checked.json')['jobs'],a,set())
    else:
        items=locked['jobs']
    assert len({c['job'] for c in items})==len(items)
    return items
def prior_state(items):
    bykey={c['job']:c for c in items}
    used=set()
    for p in (L/'runs').iterdir():
        assert p.name in bykey and read(p/'assignment.json')==bykey[p.name]
        used.add(p.name)
    st=read(L/'progress.json')
    assert set(st['active'])<=used
    if name=='v2':assert st['held'] or not st['waiting']
    else:assert st['held'] or time.time()-st['time']>45 or not st['waiting']
    return used
def main():
    global prior
    lane.free=allowed
    lane.init()
    items=inspect_jobs()
    prior=prior_state(items)
    todo=[c for c in items if c['job'] not in prior]
    base=gate.SLOTS.base
    assert base.count==4 and base.live==0 and lane.cfg['workers']==8 and lane.cfg['model']=='gpt-6.2-sol'
    base.count=8
    base.reserved=reserve
    assert gate.SLOTS.base.count==8 and allowed()
    print(name,'cap',base.count,'previous live',len(live_prior()),'to launch',len(todo),flush=True)
    if sys.argv[2]=='check':
        lane.pin()
        assert all(not (L/'runs'/c['job']).exists() for c in todo)
        cfg=dict(total_api_slots=16,api_slots=8,workers=8,model=lane.cfg['model'],manifest=sha(L/'checked.json'),
            queue=name,script=sha(P(__file__)),todo=[c['job'] for c in todo],prior=sorted(prior))
        save(ROOT/(name+'.checked.json'),cfg)
        return
    assert sys.argv[2]=='start'
    cfg=read(ROOT/(name+'.checked.json'))
    assert cfg['manifest']==sha(L/'checked.json') and cfg['script']==sha(P(__file__))
    assert cfg['todo']==[c['job'] for c in todo] and cfg['prior']==sorted(prior)
    lane.pin()
    with (ROOT/(name+'.launched')).open('x') as f:f.write(str(os.getpid()))
    active={};done=[];hold=False
    with ThreadPoolExecutor(max_workers=8) as pool:
        while True:
            for future in list(active):
                if not future.done():continue
                c=active.pop(future);z=future.result()
                done.append(c['job'])
                if z['status']=='scored':
                    meta=lane.registry[c['experiment']]
                    if z['environment']!=meta['environment']:hold=True
                elif any(w in str(z.get('reason')) for w in ('401','403','quota','balance','route_mismatch','model_mismatch','identity_mismatch')):hold=True
            legacy=live_prior()
            if not hold and todo and allowed() and len(legacy)+len(active)<8:
                lane.pin()
                while todo and len(legacy)+len(active)<8 and allowed():
                    c=todo.pop(0)
                    assert not (L/'runs'/c['job']).exists()
                    active[pool.submit(lane.ex.run_one,c)]=c
            save(ROOT/(name+'.progress.json'),dict(pid=os.getpid(),time=time.time(),api_slots=base.count,
                 previous_live=legacy,reserved=reserve(),active=[c['job'] for c in active.values()],
                 waiting=[c['job'] for c in todo],done=done,held=hold or not allowed(),live_api=base.live))
            if not active and ((not todo and not legacy) or hold or not allowed()):break
            if active:wait(active,timeout=3,return_when=FIRST_COMPLETED)
            else:time.sleep(3)
with (ROOT/(name+'.lock')).open('a') as lock:
    fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
    assert not (ROOT/(name+'.launched')).exists()
    main()
