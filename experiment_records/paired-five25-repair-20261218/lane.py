import sys,os,subprocess,shutil,tempfile,fcntl,time,json,hashlib
from pathlib import Path as P
from concurrent.futures import ThreadPoolExecutor,wait,FIRST_COMPLETED
from stage import O,D,H,B,F,N,V,sha,copy,digest,write
del sys.modules['stage']
L=P.cwd()
assert __debug__ and L==H/'five'
sys.path[:0]=[str(L),str(L/'ops'),str(L/'finish'),str(F),str(F/'repair')]
import engine,adapter,experiment10 as ex,transport_g2,transport11
from engine import gate,read,save,check
from boot10 import setup,route
cfg=read(L/'campaign.json')
old=P(cfg['original'])
baseline=read('delta.json')
node=L/'assets/node/bin/node'
def experiment(b):return digest([H.name,b['source'],b['row'],b['identity'],cfg])
registry={experiment(b):b for b in baseline}
assert len(registry)==24
def code():
    files=[p for p in L.rglob('*') if p.is_file() and p.relative_to(L).parts[0] in ('ops','delta2_evo','finish','v3','native') and p.suffix!='.pyc'] if not (L/'launched').exists() else []
    return {str(p):sha(p) for p in files+list(L.glob('*.py'))+list(L.glob('*.mjs'))+[H/'lane.py',H/'stage.py',L/'campaign.json',L/'delta.json',L/'retained.json']+
        (list((F/'swe').glob('*.py'))+list((F/'term').glob('*.py'))+[F/'repair/fix_transport.py'])}
def free():
    return not any((d/f).exists() for d in [H,L,old] for f in ['STOP','USER-STOP','HOLD','PAID_START_HOLD'])
def reserved():
    return min(4,len(read(O/'progress.json')['active']))
def choose(plan,prev,progress,started):
    waiting=[];retry=[]
    for new,prior in zip(plan['jobs'],prev):
        assert prior['row']==new['row'] and prior['behavior']==new['behavior'] and prior['label']==new['label']
        if new['job'] in started:continue
        j=prior['job'];d=O/'runs'/j
        if j in progress['waiting']:
            assert not d.exists()
            waiting.append(new)
        elif j in progress['done']:
            z=read(d/'outcome.json')
            if z['status']=='scored':continue
            a=d/'parent/audit'
            if (a/'official.json').exists():continue
            if z['reason'] not in ('gpt_invalid_sse_json','gpt_stream_missing_final_receipt'):continue
            ledger=[json.loads(line) for line in (a/'host-ledger.jsonl').read_bytes().splitlines()]
            if any(r['event']=='error' and r.get('kind')=='IncompleteRead' for r in ledger) and ledger[-1]['event']=='reconciliation_required':
                retry.append(new)
        else:assert j in progress['active']
    return retry+waiting
def init():
    check(free() and cfg['source']==V and cfg['baseline']==N and len(baseline)==cfg['max_jobs'],'scope')
    conf='delta2_evo/deployment/prep.gitconfig'
    if not (L/conf).exists():copy(old/conf,L/conf)
    assert sha(L/conf)==sha(old/conf)
    gate.MODEL=cfg['model']
    setup()
    transport_g2.install()
    import five,handover,fix_transport
    assert five.MODEL==cfg['model']=='gpt-6.2-sol' and engine.WORKER==cfg['worker']
    engine.host.evaluate=five.evaluate
    five.module=handover.modules
    for b in baseline:
        row=b['row'];five.rows[row['id']]=row
        plan=read('plans/'+row['benchmark']+'.json')['cfg']
        assert plan['model']=='gpt-6.1-terra' and plan['effort']=='low' and plan['wall']==(3000 if row['benchmark']=='swepro' else 7200)
        assert (plan['max_requests'],plan['max_tools'],plan['limit_cny'])==(400,600,50)
        assert row in plan['plan']['validation']
        if row['benchmark']!='appworld':assert sha(P(five.module(row['benchmark']).__file__))==plan['adapter']
    make=engine.make
    def v3(row,arm,exp,policy,prefix=None):
        j=make(row,arm,exp,policy,prefix)
        assert j['source']==N and policy=={'workflow':None} and arm=='parent' and not prefix and row['split']=='validation'
        assert all(j['prefix_'+k]==0 for k in engine.EMPTY)
        b=registry[exp]
        assert b['row']==row and b['source']=={'v3':V,'delta':N}[b['label']]
        return dict(j,source=b['source'])
    engine.make=v3
    original=engine.prepare_files
    def prep(j,tmp):
        mounts=original(j,tmp)
        transport11.adapt(tmp)
        if j['benchmark']=='appworld':fix_transport.adapt(tmp)
        return mounts
    engine.prepare_files=prep
    check(gate.SLOTS.count==4 and gate.SLOTS.live==0,'admission')
    gate.SLOTS.reserved=reserved
    fix_transport.install(gate,L/'logs/aw-backoff')
    assert gate.MODEL==cfg['model'] and gate.PEER=='86.53.207.207'
def jobs():
    result=[]
    for b in baseline:
        row=b['row'];d=D/'runs'/b['v3_job'];a=d/'parent/audit'
        assert sha(a/'pair-identity.json')==b['identity']
        assert engine.host.image_id(row['image_id'])==row['image_id'],row['id']
        exp=experiment(b)
        c=dict(phase='validation',row=row,label=b['label'],behavior=b['source'],policy={'workflow':None},experiment=exp,job=exp[:20])
        j=engine.make(row,'parent',exp,c['policy'])
        oldjob=read(d/'parent/job.json')
        assert j==dict(oldjob,experiment=exp,id=j['id'],source=b['source'],workerId=cfg['worker']),row['id']
        result.append(c)
    return result
def check_job(c):
    with tempfile.TemporaryDirectory(dir=L) as name:
        t=P(name)
        job=engine.make(c['row'],'parent',c['experiment'],c['policy'])
        mounts=engine.prepare_files(job,t)
        (t/'src').symlink_to(mounts[adapter.EVO/'src'])
        for item in ('evolution','profiles','package.json'):(t/item).symlink_to(adapter.EVO/item)
        (t/'node_modules').symlink_to(L/'assets/kz/node_modules')
        assert sha(t/'host/pair-loader.mjs')==sha(L/('pair-loader.mjs' if job['source']==V else 'native-loader.mjs'))
        for file in ['host/transport.mjs','host/pair-loader.mjs','infra/pair-stream.mjs','infra/pair-responses.mjs','worker.mjs']:
            assert 'gpt-6.1-terra' not in (t/file).read_text(),file
        subprocess.run([node,'--check','worker.mjs'],cwd=t,check=True,timeout=20)
        probe="""import {workerId} from './evolution/protocol.mjs';
import {readdirSync,readFileSync} from 'node:fs';
import {createHash} from 'node:crypto';
import {digest} from './src/policy.mjs';
const sums=readdirSync('src').filter(x=>x.endsWith('.mjs')).sort().map(x=>[x,createHash('sha256').update(readFileSync('src/'+x)).digest('hex')]);
import {installSolver} from './host/pair-loader.mjs';
import {route} from './host/transport.mjs';
import * as plugin from './src/plugin.mjs';
import assert from 'node:assert/strict';
const [id,source,model]=process.argv.slice(1);
assert.equal(workerId,id);assert.equal(digest(sums.length===44?Object.fromEntries(sums):sums),source);
assert.equal(route.model,model);assert.equal(route.reasoningEffort,'low');
assert.equal(typeof installSolver,'function');assert.equal(typeof plugin.apply,'function');"""
        subprocess.run([node,'--preserve-symlinks','--input-type=module','-e',probe,job['workerId'],job['source'],cfg['model']],cwd=t,check=True,timeout=25)
        if sys.argv[1]=='check' and c['job']==baseline_probe:
            for n in ['test_wire11.mjs','test_g2.mjs']:
                copy(L/'ops'/n,t/n)
                subprocess.run([node,n],cwd=t,check=True,timeout=25)
        return sha(t/'infra/pair-responses.mjs')
def pin():
    proof=route()
    assert proof['peer']=='86.53.207.207' and proof['fallback'] is False and len(proof['origins'])==2 and all(x['country']=='GB' and x['city']=='London' for x in proof['origins'])
    save('last-route.json',proof)
    print('verified',proof['peer'],proof['tls'],flush=True)
def run(plan):
    prev=read(O/'checked.json')['jobs']
    assert read(O/'delta.json')==baseline and read(O/'campaign.json')==cfg
    active={};done=[];hold=False;started=set()
    assert free() and not any((O/x).exists() for x in ('STOP','USER-STOP','HOLD','PAID_START_HOLD'))
    state=read(O/'progress.json')
    assert not state['held']
    if state['active'] or state['waiting']:
        with (O/'HOLD').open('x') as f:f.write('handoff to '+str(L))
    for _ in range(90):
        state=read(O/'progress.json')
        if state['held'] or not (state['active'] or state['waiting']):break
        time.sleep(1)
    else:raise RuntimeError('handoff not acknowledged')
    print('handoff acknowledged',len(state['active']),len(state['waiting']),flush=True)
    assert not list((L/'runs').iterdir())
    with (L/'launched').open('x') as f:f.write(str(time.time()))
    with ThreadPoolExecutor(max_workers=cfg['workers']) as pool:
        while True:
            for future in list(active):
                if not future.done():continue
                c=active.pop(future)
                z=future.result();done.append(z)
                if z['status']=='scored':
                    prev=next(x for x in baseline if x['row']['id']==z['task'] and x['label']==c['label'])
                    if prev['environment']!=z['environment']:hold=True
                elif any(w in str(z.get('reason')) for w in ('401','403','quota','balance','route_mismatch','model_mismatch','identity_mismatch')):hold=True
            ancestor=read(O/'progress.json')
            if any((O/x).exists() for x in ('STOP','USER-STOP','PAID_START_HOLD')):hold=True
            if ancestor['active'] or ancestor['waiting']:
                assert ancestor['held'] and (O/'HOLD').read_text()=='handoff to '+str(L)
            todo=choose(plan,prev,ancestor,started)
            live=len(ancestor['active'])
            capacity=cfg['workers']-live
            if not hold and free() and todo and live<4 and len(active)<capacity:
                pin()
                while todo and len(active)<capacity and free():
                    c=todo.pop(0)
                    started.add(c['job'])
                    assert not (L/'runs'/c['job']).exists()
                    active[pool.submit(ex.run_one,c)]=c
            state=dict(pid=os.getpid(),time=time.time(),held=hold or not free(),active=[c['job'] for c in active.values()],
                       waiting=[c['job'] for c in todo],done=[x['job'] for x in done],reserved=reserved())
            save('progress.json',state)
            if not active:
                if not todo and not live:
                    save('complete.json',state)
                    break
                if hold or not free():break
                time.sleep(3)
                continue
            wait(active,timeout=5,return_when=FIRST_COMPLETED)
if __name__=='__main__':
    os.umask(0o077)
    with open('sample.lock','a') as f:
        fcntl.flock(f,fcntl.LOCK_EX|fcntl.LOCK_NB)
        assert not (L/'launched').exists()
        init()
        cases=jobs()
        baseline_probe=cases[0]['job']
        proof={c['label']+'/'+c['row']['benchmark']:check_job(c) for c in cases}
        plan=dict(jobs=cases,files=code(),proof=proof)
        pin()
        if sys.argv[1]=='check':
            save('checked.json',plan)
            print('CHECKED',L.name,len(cases),cfg['model'],list(proof))
        elif sys.argv[1]=='start':
            assert read('checked.json')==plan and free()
            run(plan)
        else:raise ValueError()
