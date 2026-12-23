from prepare import H,B,O,L,F,W,V,N,R,read,sha,digest,dump,P
import os,shutil,sys,types,tempfile,time,json,contextlib,subprocess
from prepare import D,OLD,files,free
os.chdir(L)
sys.path[:0]=[str(L),str(L/'ops'),str(L/'finish'),str(F),str(F/'repair'),str(H)]
from swe import adapter_swe as swe
import app_plan
import engine,adapter,experiment10 as ex,transport_g2,transport11,fix_transport,five
from engine import gate,save,check,host,launch
from boot10 import setup,route
sys.path.insert(0,str(W))
import wire
cfg=read(L/'campaign.json')
assert __debug__ and L==P.cwd()==engine.ROOT
assert cfg['delta_v5']==N and cfg['recuris']==R and digest(read(H/'recuris.json'))==cfg['recuris_lock']
assert engine.WORKER==cfg['worker'] and five.MODEL==cfg['model']==gate.MODEL=='gpt-6.2-sol'
arms={'delta_v5':N,'recuris':R}
registry={}
def runtime(paid=False):
    os.umask(0o077)
    assert free()
    setup()
    transport_g2.install()
    import stream81
    assert gate.connect is stream81.connect
    wire.attach(gate,stream81)
    gate.SLOTS.count=cfg['api_slots']
    assert gate.SLOTS.count==16 and not gate.SLOTS.live
    fix_transport.install(gate,L/'logs/aw-backoff')
    assert gate.SLOTS.base.count==16
    engine.host.evaluate=five.evaluate
    orig=engine.prepare_files
    def prepare(job,temp):
        # The worker uses the same digest helper and transport build in both arms.
        # In the Recuris arm replace the loader before launch; no Delta plugin is installed.
        assert job['source'] in (N,R)
        overrides=orig(dict(job,source=N),temp)
        transport11.adapt(temp)
        if job['benchmark']=='appworld':fix_transport.adapt(temp)
        if job['source']==R:
            assert job['pluginLock']==cfg['recuris_lock']
            shutil.copyfile(H/'recuris-loader.mjs',temp/'host/pair-loader.mjs')
            shutil.copytree(L/'rfiles',temp/'host/rfiles')
        return overrides
    engine.prepare_files=prepare
    old_make=engine.make
    def make(row,arm,exp,policy,prefix=None):
        c=registry[exp]
        assert c['row']==row and c['policy']==policy=={'workflow':None}
        assert arm=='parent' and not prefix and c['behavior']==arms[c['label']]
        job=old_make(row,arm,exp,policy,prefix)
        assert job['source']==N and all(job['prefix_'+k]==0 for k in engine.EMPTY)
        if c['label']=='recuris':
            job=dict(job,source=R,pluginLock=cfg['recuris_lock'])
        return job
    engine.make=make
    # Keep the original Delta checker. Other sources use the dedicated Recuris checker.
    assert (L/'engine.py').read_bytes()==(D/'five/engine.py').read_bytes().replace(OLD.encode(),N.encode())
    old=engine.invoke
    def invoke(job,spec,audit,parent=None,test_gate=None):
        assert paid and test_gate is None and job['source'] in (N,R) and parent is None and free()
        assert (L/'launched').exists() and (H/'live').resolve(strict=True)==L
        assert sha(L/'pair-check.mjs')==sha(H/'recuris-check.mjs')
        return old(job,mount(spec),audit,parent,test_gate)
    engine.invoke=invoke
def mount(spec):
    return dict(spec,dockerArgs=[*spec['dockerArgs'],*host.bind(H/'python','/opt/kz-python')])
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
def case(row,arm,tag):
    exp=digest([H.name,cfg,row,arm,tag])
    c=dict(phase='validation',row=row,label=arm,behavior=arms[arm],policy={'workflow':None},experiment=exp,job=exp[:20])
    registry[exp]=c
    return c
def smoke(row,arm,tag):
    c=case(row,arm,'offline-'+tag)
    job=engine.make(row,'parent',c['experiment'],c['policy'])
    d=L/'offline'/tag/c['job'];d.mkdir(parents=True)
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
            sim(job=job,spec=mount(spec),directory=d,evo_policy=t/'policy.json',offline=True)
            return True
        host.invoke(mock,job,row['image_id'],['--network','none',*host.bind(work,row['workdir'],False)],row['workdir'])
    info=read(d/'pair-identity.json')
    reqs=[x for x in engine.lines(d/'provider-events.jsonl') if x['event']=='request']
    assert info['source']==arms[arm] and reqs and reqs[0]['requested_model']==cfg['model']
    assert info['files']==(files if arm=='delta_v5' else read(H/'recuris.json'))
    assert info['loader']==sha(L/'native-loader.mjs' if arm=='delta_v5' else H/'recuris-loader.mjs')
    assert reqs[0]['role']==('solver' if arm=='delta_v5' else 'recuris_initialize')
    ledger=engine.lines(d/'host-ledger.jsonl')
    assert any(x['event']=='reserved' for x in ledger)
    assert not any(x['event'] in ('headers','settled') for x in ledger)
    print('OFFLINE',tag,row['id'],arm,reqs[0]['role'],flush=True)
    return c['job']
