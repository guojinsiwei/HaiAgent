"""Only fresh attempts for verified supplier interruptions, at most one per task."""
import os,sys,fcntl,contextlib,time,types,tempfile,importlib,json,subprocess,traceback
from concurrent.futures import ThreadPoolExecutor,wait,FIRST_COMPLETED
from collections import Counter
from v4_bundle import H,D,L,W,F,N,OLD,P,cfg,prior,sha,digest,read,free,files,prepare
assert __name__=='__main__'

assert N=='d5ce0fbb36ecb30ca80ad7aeb4898f49b24fa48ef5f8e7b8ddc647594f1a0fea' and free()
assert (H/'five').resolve(strict=True)==L
assert sha(H/'v4_bundle.py')=='af2771e39b83a6afe7ca99f169729a6f67e651e3dc7cdff0419ef8c15401a23a'
os.umask(0o077)
lock=(H/'repair.lock').open('a')
fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
dry=sys.argv[1:]==['check']
assert dry or sys.argv[1:]==['queue']
mode='start'
plan=read(L/'checked.json')
proof=read(L/'smoke.json')
assert proof['source']==N and proof['mode']=='smoke' and proof['signature']==digest(plan)
assert plan['configuration']==cfg and cfg['workers']==8
def verify():
    assert free() and all(sha(k)==v for k,v in plan['files'].items())
verify()
os.chdir(L)
sys.path[:0]=[str(L),str(L/'ops'),str(L/'finish'),str(F),str(F/'repair'),str(W),str(H),str(D)]
import engine,adapter,experiment10 as ex,transport_g2,transport11,fix_transport,five,wire
from engine import gate,save,host,launch
from boot10 import setup,route
assert engine.ROOT==L and engine.WORKER==cfg['worker'] and cfg['model']==five.MODEL==gate.MODEL
assert read(L/'launched')['signature']==digest(plan)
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
    save('repair-route.json',proof)
    print('PINNED',proof['peer'],proof['tls'],'GB/London, fallback off',flush=True)


from swe import adapter_swe as swe
modules={b:importlib.import_module(n+'.adapter') for b,n in
         [('tb21','tbnew'),('swepro','pronew'),('longcli','longnew')]}
from path_verify import install
install(modules['tb21'])
modules['sweverified']=swe
swe.VERIFIED=tuple(c['row']['task'] for c in plan['jobs'] if c['row']['benchmark']=='sweverified')
five.module=lambda b:modules[b]
for c in plan['jobs']:five.rows[c['row']['id']]=c['row']
def run(c):
    a=ex.run_one(c)
    if a['status']=='scored':
        d=L/'runs'/c['job']/'parent/audit'
        t=read(d/'pair-transport.json')
        assert t['tokens']>0 and all(v['requested']==v['returned']==cfg['model'] and v['endpoint']==gate.ENDPOINT for v in t['versions'])
        p=read(d/'pair-identity.json')
        assert p['source']==N and p['files']==files
    return a


def candidate(c):
    base=L/'runs'/c['job']
    result=read(base/'outcome.json')
    a=base/'parent/audit'
    if result.get('status')!='error' or result.get('reason')!='gpt_responses_error_event':return
    if result.get('official_present') or (a/'official.json').exists():return
    ev=engine.lines(a/'provider-events.jsonl')
    fail=[x for x in ev if x['event']=='response' and x.get('code')=='gpt_responses_error_event']
    if not fail or fail[-1].get('error_code')!='server_error':return
    if 'temporarily unavailable' not in str(fail[-1].get('error_message','')).lower():return
    assert read(a/'pair-identity.json')['source']==N
    exp=digest([c['experiment'],'from-scratch-transient-1'])
    new=dict(c,experiment=exp,job=exp[:20])
    j=engine.make(new['row'],'parent',exp,new['policy'])
    assert j['source']==N and not any(j['prefix_'+key] for key in engine.EMPTY)
    return new
def scan(st):
    for c in plan['jobs']:
        if st['errors'].get(c['job'])!='gpt_responses_error_event':continue
        fresh=candidate(c)
        if not fresh:continue
        case=L/'repairs'/(c['job']+'.json')
        if not dry and not case.exists():
            case.parent.mkdir(exist_ok=True)
            save(case,fresh)
        if case.exists():assert read(case)==fresh
        if not (L/'runs'/fresh['job']).exists():yield c,fresh
pin()
st=read('progress.json')
print('eligible',[(c['job'],n['job']) for c,n in scan(st)],flush=True)
if dry:sys.exit(0)
while free():
    st=read('progress.json')
    todo=list(scan(st))
    if not st['waiting'] and len(st['active'])<cfg['workers']:
        if todo:
            c,fresh=todo[0]
            verify()
            pin()
            assert candidate(c)==fresh and free()
            assert not (L/'runs'/fresh['job']).exists()
            print('FRESH',c['job'],fresh['job'],flush=True)
            run(fresh)
            continue
        if len(st['done'])==25:break
    save('repair-queue.json',dict(time=time.time(),pending=[c['job'] for c,n in todo],pid=os.getpid()))
    if time.time()-st['time']>300 and len(st['done'])<25:break
    time.sleep(12)
