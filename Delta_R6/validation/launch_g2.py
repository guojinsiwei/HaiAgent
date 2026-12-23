"""Frozen validation only. No optimizer, replacements, auto-retries, or new task IDs."""
import time,os,sys,fcntl,traceback,shutil
from concurrent.futures import ThreadPoolExecutor,wait,FIRST_COMPLETED
from collections import Counter
from pathlib import Path
import engine,train
from engine import ROOT,read,save,lines,check,digest,gate
from preflight_g2 import key,signature
from freeze_g2 import GEN,R6,ORIGIN,TRAIN,ID,frozen_cases
from admission import Admission
from report import report

def inventory():
    plan=read('plan-g2.json')
    check(digest(read('generation-2.json'))==plan['generation']==GEN and plan['training']==TRAIN,'generation')
    check(plan['cases']==frozen_cases(),'reconstruct')
    audits=read('checks.json')
    tested={a['task']:a for a in audits}
    check(len(tested)==len(audits)==29,'coverage')
    cases=plan['cases']
    for case in cases:
        if case['source']=='missing':continue
        rec=tested[case['task']]
        check(rec['signature']==signature() and rec['paid']==0,'preflight drift')
        if not rec['ok']:
            case.update(status='error',reason='offline '+rec['reason']);continue
        check(rec['review']==case['review'] and rec['action']==case['action'] and rec['verified'],'policy mismatch')
    to_run=[c for c in cases if c['status']=='pending']
    check(0<len(to_run)<=15 and all(c['domain']=='swegym' and c['review'] and c['source']=='fresh' for c in to_run),'unexpected scope')
    check(all(read(p/'progress.json')['status']=='complete' for p in (R6,ORIGIN)),'other controller')
    cfg=dict(name='R6-generation2-heldout',source=engine.SOURCE,generation=GEN,training=TRAIN,anchors=ID,
             inputs=digest(train.inputs()),plan=digest(plan['cases']),checks=digest(audits),
             endpoint=gate.ENDPOINT,peer=gate.PEER,model=gate.MODEL,effort='low',
             wall=7200,max_requests=400,max_tools=600,limit_cny=50,api_slots=4,workers=8,
             tasks=[x['task'] for x in to_run],frozen=True)
    return cases,cfg

def audit_log(a):
    v=lines(a/'provider-events.jsonl') if (a/'provider-events.jsonl').exists() else []
    return dict(physical=sum(e['tokens'] for e in v if e['event']=='settlement_accepted'),
        requests=sum(e['event']=='request' for e in v),settled=sum(e['event']=='settlement_accepted' for e in v),
        returned=sorted(set(e.get('returned_model') or 'missing' for e in v if e['event']=='llm_identity')))
def execute(c,tag):
    d=ROOT/'runs'/key(c)
    exp=digest([tag,c['task'],c['policy']])
    d.mkdir()
    result=dict(c,experiment=exp)
    a=d/'child/audit'
    try:
        parent=d/'parent/audit';parent.mkdir(parents=True)
        shutil.copyfile(Path(c['path'])/'parent/audit/tape.json',parent/'tape.json')
        save(d/'source.json',dict(campaign=tag,case=c))
        b=engine.solve(c['row'],'child',exp,c['policy'],d,c['prefix'])
        check(b['environment']==c['environment'],'changed environment')
        proof=read(a/'prefix-proof.json')
        check(proof['origin']==c['policy']['r6']['origin'] and proof['experiment']==exp,'old prefix')
        ev=lines(next((a/'kz').glob('*.jsonl')))
        t,=[e for e in ev if e['event']=='train_decision']
        check(t['action']==c['action'] and t['context']==c['policy']['r6']['context'] and t['generation']==GEN and
              t['review']==c['review'] and t['mode']=='validation','unexpected runtime policy')
        traces=[e for e in ev if e['event'].startswith('r6_review_')]
        requested=sum(e['event']=='r6_review_requested' for e in traces)
        check(requested<=int(c['review']),'duplicate review')
        calls=[e for e in lines(a/'provider-events.jsonl') if e['event']=='request']
        check(calls[0]['logical_request']==proof['first_paid_logical'] and
              audit_log(a)['physical']==b['physical'],'receipt mismatch')
        result.update(status='scored',candidate={k:b[k] for k in ('score','tokens','versions')},
            requested=requested,events=traces,physical=b['physical'])
    except Exception as exc:
        (d/'failure.log').write_text(traceback.format_exc())
        reason=type(exc).__name__
        if (a/'provider-stop.json').exists():reason=read(a/'provider-stop.json').get('reason',reason)
        result.update(status='error',reason=reason,**audit_log(a))
    save(d/'outcome.json',result)
    print('RESULT',c['task'],result['status'],result.get('reason'),result.get('candidate',{}).get('score'),flush=True)
    return result

def run(mode):
    engine.setup()
    cases,cfg=inventory()
    tag=digest(cfg)
    print('VALIDATION',tag,len(cfg['tasks']),Counter(c['source'] for c in cases),flush=True)
    check(gate.MODEL=='gpt-6.2-sol' and gate.PEER=='86.53.207.207','model or ingress')
    route=gate.verify()
    check(route['peer']==cfg['peer'] and not route['fallback'],'route')
    if mode=='check':
        save('prelaunch.json',dict(experiment=tag,route=route,summary=report(cases)));return
    check(read('prelaunch.json')['experiment']==tag,'prelaunch')
    train.locked(ROOT/'campaign.json',cfg);save('ingress-start.json',route)
    gate.SLOTS=Admission(4,lambda:0)
    runs=ROOT/'runs';runs.mkdir(exist_ok=True)
    todo=[];active={};table={c['task']:c for c in cases}
    for task in cfg['tasks']:
        c=table[task];d=runs/key(c)
        if d.exists():
            z=read(d/'outcome.json')
            check(z['experiment']==digest([tag,c['task'],c['policy']]),'unresolved or changed job')
            table[task]=z
        else:todo.append(c)
    def status(stage):
        rows=list(table.values())
        data=report(rows)
        save('progress.json',dict(experiment=tag,generation=GEN,status=stage,time=time.time(),
             active=list(active.values()),waiting=[c['task'] for c in todo],
             summary=data['summary'],domains=data['domains']))
        save('results.json',dict(rows=rows,report=data))
    def held():return any((p/'HOLD').exists() for p in (ROOT,R6,ORIGIN))
    streak=0
    with ThreadPoolExecutor(max_workers=8) as pool:
        while active or todo:
            for f in list(active):
                if f.done():
                    z=f.result();table[active.pop(f)]=z
                    streak=0 if z['status']=='scored' else streak+1
            while todo and not held() and streak<3 and len(active)<8:
                check(digest(train.inputs())==cfg['inputs'] and digest(read('generation-2.json'))==GEN,'frozen sources changed')
                case=todo.pop(0)
                active[pool.submit(execute,case,tag)]=case['task']
            if not active:break
            status('running')
            wait(list(active),timeout=5,return_when=FIRST_COMPLETED)
    status('held' if held() else 'needs_inspection' if todo else 'complete')
if __name__=='__main__':
    os.umask(0o077)
    check(sys.argv[1:] in (['check'],['start']),'use check or start')
    with open('validation.lock','a') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        run(sys.argv[1])
