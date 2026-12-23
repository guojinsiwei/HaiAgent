"""Single fresh candidate. 'smoke' never sends inference; 'start' requires final source pin."""
import os,sys,fcntl,contextlib,time,types,tempfile,importlib,json,subprocess,traceback
from concurrent.futures import ThreadPoolExecutor,wait,FIRST_COMPLETED
from collections import Counter
from v4_bundle import H,D,L,W,F,N,OLD,P,cfg,prior,sha,digest,read,free,files,prepare
assert __name__=='__main__'
lock=(H/'run.lock').open('a')
fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
mode=sys.argv[1]
assert mode in ('rehearse','smoke','start') and N==sys.argv[2]
assert mode=='rehearse' or N!=OLD
prepare()
import engine,adapter,experiment10 as ex,transport_g2,transport11,fix_transport,five,wire
from engine import gate,save,host,launch
from boot10 import setup,route
assert engine.ROOT==L and engine.WORKER==cfg['worker'] and cfg['model']==five.MODEL==gate.MODEL
assert not list((L/'runs').iterdir()) and not (H/'launched').exists()
setup()
transport_g2.install()
import stream81
assert gate.connect is stream81.connect
wire.attach(gate,stream81)
gate.SLOTS.count=cfg['api_slots']
assert gate.SLOTS.count==16 and not gate.SLOTS.live
fix_transport.install(gate,L/'logs/aw-backoff')
assert gate.SLOTS.base.count==16
host.evaluate=five.evaluate
original=engine.prepare_files
def overlay(job,tmp):
    assert job['source']==N and job['arm']=='parent' and job['policy']=={'workflow':None}
    overrides=original(job,tmp)
    transport11.adapt(tmp)
    if job['benchmark']=='appworld':fix_transport.adapt(tmp)
    return overrides
engine.prepare_files=overlay
invoke=engine.invoke
def mounted(spec):
    return dict(spec,dockerArgs=[*spec['dockerArgs'],*host.bind(D/'python','/opt/kz-python')])
def guarded(job,spec,audit,parent=None,test_gate=None):
    assert mode=='start' and free() and parent is None and test_gate is None and job['source']==N
    return invoke(job,mounted(spec),audit)
engine.invoke=guarded

def pin():
    proof=route()
    assert proof['peer']==wire.IP=='86.53.207.207' and proof['fallback'] is False
    assert len(proof['origins'])==2 and all((x['country'],x['city'])==('GB','London') for x in proof['origins'])
    with contextlib.closing(wire.dial(lambda phase,**kw:None)) as link:
        link.request('HEAD','/v1/responses')
        link.last=time.monotonic()
        link.getresponse()
        assert 200<=link.status<500 and link.status not in (408,429) and link.sock.getpeername()[0]==proof['peer']
    save('last-route.json',proof)
    print('PINNED',proof['peer'],proof['tls'],'GB/London, fallback off',flush=True)

def smoke(c,tag):
    row=c['row']
    job=engine.make(row,'parent',digest([c['experiment'],tag]),c['policy'])
    dest=L/'offline'/tag/c['job']
    dest.mkdir(parents=True)
    with tempfile.TemporaryDirectory(dir=L) as tmp:
        t=P(tmp)
        work=t/'work';work.mkdir()
        (work/'EVO_TASK.md').write_text('Offline smoke test. Reply OK.')
        def mock(spec):
            mounts=engine.prepare_files(job,t)
            def selected(src,dst,read_only=True):
                return host.bind(mounts.get(src,src),dst,read_only)
            orig=launch.solve
            sim=types.FunctionType(orig.__code__,dict(orig.__globals__,bind=selected),orig.__name__,orig.__defaults__)
            sim.__kwdefaults__=orig.__kwdefaults__
            sim(job=job,spec=mounted(spec),directory=dest,evo_policy=t/'policy.json',offline=True)
            return True
        host.invoke(mock,job,row['image_id'],['--network','none',*host.bind(work,row['workdir'],False)],row['workdir'])
    info=read(dest/'pair-identity.json')
    assert info['source']==N and info['files']==files and info['loader']==sha(L/'native-loader.mjs')
    reqs=[x for x in engine.lines(dest/'provider-events.jsonl') if x['event']=='request']
    assert reqs and reqs[0]['role']=='solver' and reqs[0]['requested_model']==cfg['model']
    e=Counter(x['event'] for x in engine.lines(dest/'host-ledger.jsonl'))
    assert e['reserved'] and not e['headers'] and not e['settled']
    print('OFFLINE',row['id'],'solver',flush=True)
    return c['job']

def build():
    from swe import adapter_swe as swe
    pack={b:read(D/'five/plans'/(b+'.json')) for b in prior['groups']}
    assert len(pack)==5
    pins={str(f):sha(f) for f in [H/'run.py',H/'v4_bundle.py',H/'source.json',L/'campaign.json',
              W/'wire.py',F/'repair/fix_transport.py',D/'five/checked.json',D/'python/bin/python3']}
    for rel in ['native','delta2_evo','finish','ops']:
        for f in (L/rel).rglob('*'):
            if f.is_file():pins[str(f)]=sha(f)
    for f in L.iterdir():
        if f.is_file() and f.suffix in ('.py','.mjs'):pins[str(f)]=sha(f)
    for b,plan in pack.items():
        pins[str(D/'five/plans'/(b+'.json'))]=sha(D/'five/plans'/(b+'.json'))
        for k,v in plan['proof'].items():
            assert sha(k)==v,k
            pins[k]=v
    modules={b:importlib.import_module(n+'.adapter') for b,n in
             [('tb21','tbnew'),('swepro','pronew'),('longcli','longnew')]}
    for b,m in modules.items():
        assert P(m.__file__).is_relative_to(D) and m.catalog(b)==pack[b]['rows'],b
    if mode!='rehearse':
        from path_verify import install
        pins[str(H/'path_verify.py')]=sha(H/'path_verify.py')
        install(modules['tb21'])
    modules['sweverified']=swe
    swe.VERIFIED=tuple(r['task'] for r in pack['sweverified']['rows'])
    assert [swe.one('sweverified',t) for t in swe.VERIFIED]==pack['sweverified']['rows']
    five.module=lambda b:modules[b]
    old=[c for c in prior['jobs'] if c['label']=='delta']
    assert len(old)==25 and {r['id']:r for v in pack.values() for r in v['rows']}=={c['row']['id']:c['row'] for c in old}
    assert {c['row']['id']:c['row'] for c in prior['jobs'] if c['label']=='recuris'}=={c['row']['id']:c['row'] for c in old}
    data=launch.META['app_data']
    jobs=[]
    for c in old:
        r=c['row']
        assert r['id'] not in five.rows and host.image_id(r['image_id'])==r['image_id']
        if r['benchmark']=='appworld':
            assert sha(data/'tasks'/r['task']/'specs.json')==r['spec'] and host.image_id(launch.META['app_image'])==r['image_id']
        exp=digest([H.name,cfg,r,c['experiment'],digest(pins)])
        case=dict(row=r,experiment=exp,job=exp[:20],label='delta_v4',phase='validation',policy={'workflow':None},behavior=N)
        job=engine.make(r,'parent',exp,case['policy'])
        assert job['source']==N and not any(job['prefix_'+k] for k in engine.EMPTY)
        jobs.append(case)
        five.rows[r['id']]=r
    assert len(set(c['job'] for c in jobs))==25
    return dict(jobs=jobs,files=pins,groups=list(pack),configuration=cfg,excluded=prior['excluded'])

def run(c):
    a=ex.run_one(c)
    if a['status']=='scored':
        d=L/'runs'/c['job']/'parent/audit'
        t=read(d/'pair-transport.json')
        assert t['tokens']>0 and all(v['requested']==v['returned']==cfg['model'] and v['endpoint']==gate.ENDPOINT for v in t['versions'])
        p=read(d/'pair-identity.json')
        assert p['source']==N and p['files']==files
    return a

def dispatch(plan):
    signature=digest(plan)
    record=read(L/'smoke.json')
    assert record['mode']=='smoke' and record['signature']==signature and len(record['offline'])==5
    assert read(L/'checked.json')==plan and free()
    jobs=plan['jobs']
    pending=list(jobs)
    active={};done=[];errors={}
    (H/'five').symlink_to(L)
    with (L/'launched').open('x') as log:
        json.dump(dict(pid=os.getpid(),start=time.time(),source=N,n=len(jobs),signature=signature),log)
    def status():
        save('progress.json',dict(pid=os.getpid(),time=time.time(),api_slots=gate.SLOTS.base.count,held=not free(),
            active=[c['job'] for c in active.values()],waiting=[c['job'] for c in pending],preparing=[],done=done,errors=errors))
    with ThreadPoolExecutor(cfg['workers']) as pool:
        while True:
            for k in list(active):
                if not k.done():continue
                c=active.pop(k);j=c['job']
                try:z=k.result()
                except Exception as e:
                    (L/'logs'/(j+'.error')).write_text(traceback.format_exc())
                    z=dict(status='error',reason=type(e).__name__)
                done.append(j)
                if z['status']!='scored':
                    errors[j]=z.get('reason','unverified')
                    print('FAULT',j,errors[j],flush=True)
            while free() and pending and len(active)<cfg['workers']:
                assert all(sha(P(k))==v for k,v in plan['files'].items())
                c=pending.pop(0)
                assert not (L/'runs'/c['job']).exists()
                active[pool.submit(run,c)]=c
                status()
                time.sleep(0.55)
            status()
            if not active:break
            wait(active,timeout=4,return_when=FIRST_COMPLETED)
    if free() and len(done)==25:save('complete.json',read('progress.json'))

plan=build()
print('READY',len(plan['jobs']),'tasks',plan['groups'],flush=True)
pin()
if mode=='start':
    dispatch(plan)
else:
    tag='gate-'+str(time.time_ns())
    sample=[next(c for c in plan['jobs'] if c['row']['benchmark']==b) for b in plan['groups']]
    with ThreadPoolExecutor(5) as pool:
        smoke_jobs=list(pool.map(lambda c:smoke(c,tag),sample))
    save('checked.json',plan)
    save('smoke.json',dict(signature=digest(plan),offline=smoke_jobs,mode=mode,source=N,tag=tag))
    print('PASSED',mode,'source',N,'no model calls',flush=True)
