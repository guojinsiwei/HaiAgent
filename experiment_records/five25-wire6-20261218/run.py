"""Cold-start the six unscored originals, without reopening their ledgers."""
from pathlib import Path as P
import os,sys,json,fcntl,hashlib,time,shutil,subprocess,contextlib
from concurrent.futures import ThreadPoolExecutor,wait,FIRST_COMPLETED
os.umask(0o077)
root=P(__file__).resolve().parent
B=root.parent
name,mode=sys.argv[1:]
prior=B/{'delta':'paired-five25-repair-20261218','v2':'v2-fixed-five25-sol-20261218'}[name]
expected={'delta':{'ded7cb267140e87cd003','a73a17c18475357fb229'},
 'v2':{'372bb991280c19fce28f','80396d04ddb3b1a4ec9e','adf399dc3dc9556db48f','ef699e27599ac07ca8e3'}}[name]
H=root/name
L=H/'five'
H.mkdir(exist_ok=True)
def read(p):return json.loads(p.read_bytes())
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def lines(p):return list(map(json.loads,p.read_bytes().splitlines()))
def verify_old():
    old=prior/'five'
    assert (prior/'HOLD').read_text()=='transfer:five25-api16-20261218'
    assert not any((p/s).exists() for p in [prior,old,root,H,L] for s in ('USER-STOP','STOP','PAID_START_HOLD'))
    locked=read(old/'checked.json')
    selected={}
    for c in locked['jobs']:
        key=c['job']
        if key not in expected:continue
        d=old/'runs'/key;a=d/'parent/audit'
        assert c==read(d/'assignment.json') and c['label']==name
        z=read(d/'outcome.json')
        assert z['status']=='error' and z['reason'] in ('gpt_invalid_sse_json','gpt_stream_missing_final_receipt')
        assert not (a/'official.json').exists() and not (d/'parent/result.json').exists()
        assert read(a/'pair-identity.json')['source']==c['behavior']
        ledger=lines(a/'host-ledger.jsonl')
        last=ledger[-2]
        assert last['kind']=='TimeoutError' and ledger[-1]['event']=='reconciliation_required'
        assert ledger[-1]['lease']==last['lease']
        failure=next(e for e in reversed(lines(a/'transport81.jsonl')) if e['phase']=='read_error')
        assert failure['lease']==last['lease'] and failure['idle_s']>354
        selected[key]=c
    assert set(selected)==expected
    return selected
def setup():
    for n in ('stage.py','lane.py','stability.py'):
        s=(prior/n).read_text()
        if n=='stage.py':s=s.replace('B=H.parent\n','B=H.parent.parent\n')
        if not (H/n).exists():(H/n).write_text(s)
        assert (H/n).read_text()==s
    sys.path.insert(0,str(H))
    import stage
    assert stage.B==B
    stage.stage('five')
    for n in ('delta.json','retained.json'):
        if not (L/n).exists():shutil.copyfile(prior/'five'/n,L/n)
    os.chdir(L)
    import lane,wire
    lane.init()
    import stream81
    assert lane.gate.connect is stream81.connect
    wire.attach(lane.gate,stream81)
    lane.gate.SLOTS.base.count=8
    lane.gate.SLOTS.base.reserved=lambda:0
    assert lane.cfg==read(prior/'five/campaign.json')
    for path,checksum in read(prior/'five/checked.json')['files'].items():
        p=P(path)
        if p.is_relative_to(prior/'five'):
            assert sha(L/p.relative_to(prior/'five'))==checksum,path
        elif p!=prior/'stage.py':assert sha(p)==checksum
    return lane,wire
def run():
    assert not (L/'launched').exists()
    selected=verify_old()
    lane,wire=setup()
    assert not list((L/'runs').iterdir())
    lane.pin()
    with contextlib.closing(wire.dial(lambda phase,**kw:print(name,phase,kw,flush=True))) as link:
        link.request('HEAD','/v1/responses')
        link.last=time.monotonic()
        link.getresponse()
        assert 200<=link.status<500 and link.status not in (408,429)
        print('HEAD',link.status,flush=True)
    cases=[]
    lane.baseline_probe=None
    sys.argv[1]=mode  # lane.check_job also runs the original protocol tests in check mode
    for c in lane.jobs():
        if c['label']!=name:continue
        m=[prev for prev in selected.values() if prev['row']==c['row']]
        if not m:continue
        assert len(m)==1
        prev=m[0]
        assert c==dict(prev,experiment=c['experiment'],job=c['job']) and c['job']!=prev['job']
        assert read(prior/'five/runs'/prev['job']/'parent/job.json')['source']==c['behavior']
        j=lane.engine.make(c['row'],'parent',c['experiment'],c['policy'])
        assert all(j['prefix_'+k]==0 for k in ('requests','spent','seconds','tokens'))
        if not cases:lane.baseline_probe=c['job'] if mode=='check' else None
        lane.check_job(c)
        cases.append(c)
    assert len(cases)==len(expected)
    pins={str(p):sha(p) for p in [root/'wire.py',root/'run.py',*sorted((root/'deps').rglob('*.py'))]}
    plan=dict(jobs=cases,prior=sorted(expected),api_slots=8,transport=pins,files=lane.code())
    if mode=='check':
        lane.save('checked.json',plan)
        print('CHECKED',name,len(cases))
        return
    assert mode=='start' and read(L/'checked.json')==plan and lane.free()
    assert verify_old()==selected
    with (L/'launched').open('x') as f:f.write(str(time.time()))
    with ThreadPoolExecutor(max_workers=8) as pool:
        active={};done=[]
        for c in cases:
            assert lane.free() and not (L/'runs'/c['job']).exists()
            active[pool.submit(lane.ex.run_one,c)]=c
            time.sleep(1.5)
        while True:
            for future in list(active):
                if not future.done():continue
                z=future.result();c=active.pop(future)
                if z['status']=='scored':assert z['environment']==lane.registry[c['experiment']]['environment']
                done.append(c['job'])
            lane.save('progress.json',dict(pid=os.getpid(),time=time.time(),active=[c['job'] for c in active.values()],done=done,waiting=[],held=False,api_slots=8))
            if not active:break
            wait(active,timeout=4,return_when=FIRST_COMPLETED)
with (H/'batch.lock').open('a') as f:
    fcntl.flock(f,fcntl.LOCK_EX|fcntl.LOCK_NB)
    run()
