"""Replace only the unreplicable bokeh fork with a fresh matched pair, no optimizer."""
import fcntl,os,time,sys,traceback
from concurrent.futures import ThreadPoolExecutor
import engine,train
from admission import Admission
from engine import ROOT,read,save,check,lines,digest,gate,NATIVE,solve
from pair_probe import case,program,MAIN,TASK,filehash,GEN
from report import report

def slots():
    p=read(MAIN/'progress.json')
    check(p['experiment']==digest(read(MAIN/'campaign.json')),'campaign drift')
    if p['status']=='complete' and not p['active']:return 0
    if p['status']!='running' or p['waiting'] or time.time()-p['time']>90:return 4
    return min(4,len(p['active']))

def held():
    return any((p/'HOLD').exists() for p in (ROOT,MAIN))
def verify():
    proof=read('pair-test.json')
    check(proof['verified'] and proof['generation']==GEN and proof['source']==engine.SOURCE and
          all(filehash(ROOT/n)==v for n,v in proof['hashes'].items()),'test drift')
    check(filehash(MAIN/'plan-g2.json')==filehash(ROOT/'plan-g2.json') and
          digest(read('generation-2.json'))==GEN,'validation source')
    r,=[z for z in read(MAIN/'checks.json') if z['task']==TASK]
    check(not r['ok'] and r['reason']=='prefix_state_mismatch' and TASK not in read(MAIN/'campaign.json')['tasks'],'duplicate task')
    check(gate.MODEL=='gpt-6.2-sol' and gate.PEER=='86.53.207.207','route drift')
    return dict(name='G2 matched replacement',task=TASK,split='validation',generation=GEN,
       parent_campaign=digest(read(MAIN/'campaign.json')),code=digest(train.inputs()),
       solver=engine.SOURCE,repair='stable_glob_page_both_arms',proof=digest(proof),
       shared_slots=4,workers=1,branch_cny=50,wall=7200,model=gate.MODEL,peer=gate.PEER)

def main():
    os.umask(0o077)
    engine.setup()
    c=case()
    cfg=verify()
    print('READY',digest(cfg),cfg['task'],slots(),flush=True)
    if sys.argv[1:]==['check']:return
    check(sys.argv[1:]==['start'] and not held() and not (ROOT/'runs').exists(),'not fresh')
    train.locked(ROOT/'campaign.json',cfg)
    exp=digest(cfg);d=ROOT/'runs'/digest(TASK)[:16]
    d.mkdir(parents=True)
    def status(s):
        save('progress.json',dict(task=TASK,experiment=exp,status=s,time=time.time(),other_reserved=slots()))
    def wait_gate():
        while slots()>=4:
            check(not held(),'hold')
            status('waiting_for_capacity')
            time.sleep(10)
        check(not held() and verify()==cfg,'scope')
        route=gate.verify()
        check(route['peer']==cfg['peer'] and not route['fallback'],'route')
        save('ingress.json',route)
    gate.SLOTS=Admission(4,slots)
    try:
        wait_gate()
        status('parent')
        a=solve(c['row'],'parent',exp,NATIVE,d)
        pa=d/'parent/audit'
        prefix,policy=program(pa,exp)
        wait_gate()
        status('child')
        b=solve(c['row'],'child',exp,policy,d,prefix)
        ch=d/'child/audit'
        check(a['environment']==b['environment']==c['environment'],'environment')
        proof=read(ch/'prefix-proof.json')
        check(proof['origin']==policy['r6']['origin'] and proof['verified'],'prefix')
        def glob_signature(folder):
            p=folder/'glob-views.jsonl'
            return [(x['paths'],x['sorted'],x['page']) for x in lines(p)] if p.exists() else []
        check(glob_signature(pa)==glob_signature(ch),'listing drift')
        events=lines(next((ch/'kz').glob('*.jsonl')))
        t,=[e for e in events if e['event']=='train_decision']
        check(t['generation']==GEN and t['action']==policy['r6']['expected'] and t['review'],'action')
        v=[e for e in events if e['event'].startswith('r6_review_')]
        r=dict(task=TASK,experiment=exp,source='fresh',domain='swegym',status='scored',
          native=a,candidate=b,physical=a['physical']+b['physical'],action=t['action'],
          review=True,requested=sum(e['event']=='r6_review_requested' for e in v),
          replacement=True,events=v,prefix=prefix,split='validation')
        save(d/'outcome.json',r)
        status('complete')
    except Exception:
        (d/'failure.log').write_text(traceback.format_exc())
        status('needs_inspection')
        raise
    while True:
        p=read(MAIN/'progress.json')
        if p['status'] in ('complete','held','needs_inspection'):break
        time.sleep(12)
    rows=read(MAIN/'results.json')['rows']
    check(sum(x['task']==TASK and x['status']=='error' for x in rows)==1,'no replacement needed')
    new=[r if x['task']==TASK else x for x in rows]
    save('combined.json',dict(rows=new,report=report(new),amendment=TASK))
if __name__=='__main__':
    with open('supplement.lock','a') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        main()
