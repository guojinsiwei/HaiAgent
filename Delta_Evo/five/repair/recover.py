"""One approved fresh attempt per failed case, plus two zero-adaptation arms."""
from stage_bridge import OLD,NEW,BASE,PLAN,initialize,integrity,sha,ROOT
from transition import remaining,owned
import engine,five,r12arm,fix_transport
import os,time,sys,tempfile,shutil,subprocess,fcntl
from pathlib import Path
from collections import Counter
from concurrent.futures import ThreadPoolExecutor, wait, FIRST_COMPLETED
from engine import check,digest,read,save,lines,gate
from design10 import locked

FIX={'87dae771eb3d28695965':'server_error','61bf464dbaa574eed108':'invalid_prompt',
     '43bf654aba33a1a65ef9':'gateway_502','a8f5dec2f1bbfeb615e8':'upstream_error'}
HERE=Path(__file__).resolve().parent
def code():
    return {f:sha(HERE/f) for f in ('recover.py','stage_bridge.py','transition.py','r12arm.py','fix_transport.py','test_approof.mjs')}
def repair(c):
    key=c['job']
    d=OLD/'runs'/key
    a=d/'parent/audit'
    outcome=read(d/'outcome.json')
    check(read(d/'assignment.json')==c and c['row']['benchmark']=='appworld'
          and outcome['job']==key and outcome['status']=='error' and outcome['official_present'] is False
          and not (a/'official.json').exists() and not (d/'parent/result.json').exists(),'prior result')
    events=lines(a/'provider-events.jsonl')
    host=lines(a/'host-ledger.jsonl')
    req=[e for e in events if e['event']=='request']
    last=req[-1]
    event={e['event']:e for e in events if e.get('lease')==last['lease']}
    resp=event['response']
    cause='gateway_502' if resp['status']==502 else resp['error_code']
    unresolved=[e for e in host if e['event']=='reconciliation_required']
    check(cause==FIX[key] and 'release' not in event and 'settlement_accepted' not in event
          and 'reconciliation_required' in event and len(unresolved)==1 and unresolved[0]['lease']==last['lease']
          and unresolved[0].get('usage') is None and last['requested_model']==five.MODEL,'unmatched interruption')
    proof=dict(job=key,cause=cause,official=False,request=last['logical_request'],role=last['role'],
               lease=last['lease'],elapsed_ms=resp['elapsed_ms'],message=resp.get('error_message'),
               request_ids=event['response_headers'].get('ids'),previous_spent=unresolved[0]['spent'],
               ledger=sha(a/'host-ledger.jsonl'),wire=sha(a/'provider-events.jsonl'),unresolved=True)
    exp=digest(['fresh-appworld-1',c['experiment'],proof,sha(fix_transport.__file__)])
    fresh=dict(c,experiment=exp,job=exp[:20])
    job=engine.make(c['row'],'parent',exp,c['policy'])
    check(job==dict(read(d/'parent/job.json'),id=job['id'],experiment=exp)
          and all(not job['prefix_'+k] for k in engine.EMPTY),'config drift')
    return fresh,proof

def install():
    info=initialize()
    old=engine.prepare_files
    def prepare(j,tmp):
        result=old(j,tmp)
        if j['benchmark']=='appworld':fix_transport.adapt(tmp)
        return result
    engine.prepare_files=prepare
    return info

def materialize(info):
    check(owned() and ROOT==NEW,'no handoff')
    plans={};existing={};extras={};repairs=[];proof={}
    for b in PLAN:
        src=read(NEW/'plans'/(b+'.json'))
        cfg=src['cfg'];rows,adapter=five.prepare(b)
        check(rows==cfg['plan']['validation'] and len(rows)==6 and adapter==cfg['adapter']
              and cfg['model']==five.MODEL and cfg['effort']=='low' and cfg['wall']==(3000 if b=='swepro' else 7200)
              and cfg['max_requests']==400 and cfg['max_tools']==600 and cfg['limit_cny']==50
              and (cfg['workers'],cfg['api_slots'])==(8,4) and cfg['peer']==gate.PEER
              and cfg['endpoint']==gate.ENDPOINT and src['jobs']==five.ex.cases(cfg,'validation',five.ARMS),
              'benchmark or budget drift '+b)
        for r in rows:five.rows[r['id']]=r
        plans[b]=[]
        for c in src['jobs']:
            k=c['job'];d=OLD/'runs'/k
            if k in FIX:
                f,proof[k]=repair(c)
                repairs.append(f)
            elif d.exists():
                check(read(d/'assignment.json')==c and (k in remaining() or (d/'outcome.json').is_file()),'old job')
                existing[k]=c
            else:plans[b].append(c)
        if b=='appworld':continue
        extras[b]=[]
        for i,row in enumerate(rows):
            for name in (('semantic','r12') if i%2==0 else ('r12','semantic')):
                v=info[name]
                exp=digest(['transfer-12',PLAN[b],row['id'],name,v])
                extras[b].append(dict(phase='validation',row=row,label=name,behavior=v['behavior'],
                                      policy=v['policy'],experiment=exp,job=exp[:20]))
    check(len(proof)==4 and len(plans['appworld'])==8 and len(five.rows)==30,'coverage')
    # First two repair pairs and both transfer arms have priority. Feed all
    # five suites round-robin thereafter. Current legacy runs never re-enter.
    queue=repairs[:2]+extras['tb21'][:2]+repairs[2:]+extras['longcli'][:2]
    lanes=[plans[b][:] for b in ('sweverified','appworld','tb21','swepro','longcli')]
    lanes+= [extras[b][2 if b in ('tb21','longcli') else 0:] for b in ('sweverified','swepro','tb21','longcli')]
    while any(lanes):
        for q in lanes:queue+=q[:2];del q[:2]
    scope=queue+list(existing.values())
    check(len(scope)==len({c['job'] for c in scope})==len({(c['row']['id'],c['label']) for c in scope})==108
          and Counter(c['label'] for c in scope)==dict(native=30,r11=30,semantic=24,r12=24),'duplicate assignment')
    for c in queue:
        check(not (OLD/'runs'/c['job']).exists(),'duplicate original')
        j=engine.make(c['row'],'parent',c['experiment'],c['policy'])
        wanted=info[c['label']]['source'] if c['label'] in info else five.B['baseline' if c['label']=='native' else 'candidate']
        check(j['source']==wanted and all(j['prefix_'+k]==0 for k in engine.EMPTY),'not fresh')
    return dict(original=PLAN,plugins=info,replacements=proof,legacy=existing,queue=queue,code=code(),
                workers=8,api_slots=4,model=five.MODEL,effort='low')

def verify(plan):
    row=five.rows['tb21:log-summary-date-ranges']
    smoke={n:r12arm.preflight(v,row) for n,v in plan['plugins'].items()}
    for c in plan['queue'][:2]:
        with tempfile.TemporaryDirectory(dir=ROOT) as td:
            tmp=Path(td)
            job=engine.make(c['row'],'parent',c['experiment'],c['policy'])
            engine.prepare_files(job,tmp)
            shutil.copyfile(HERE/'test_approof.mjs',tmp/'test_approof.mjs')
            subprocess.run([str(ROOT/'assets/node/bin/node'),'test_approof.mjs'],cwd=td,check=True,timeout=32)
            smoke[c['label']]=dict(source=job['source'],guard=sha(tmp/'infra/pair-responses.mjs'))
    route=five.route()
    check(route['fallback'] is False and route['peer']==gate.PEER,'pin')
    save('preflight.json',dict(route=route,bundle=smoke,plan=digest(plan),time=time.time()))
    print('PREFLIGHT PASS',len(plan['legacy']),len(plan['queue']),len(plan['replacements']),route,flush=True)

def held():
    return five.ex.blocked() or not owned() or any((OLD/k).exists() for k in ('STOP','USER-STOP'))

def execute(plan):
    # Old gate has a single-threaded socket server per task. An old task can
    # consume at most one slot and no more old tasks can be admitted.
    slots=gate.SLOTS
    check(slots.count==4 and slots.live==0 and not slots.waiters,'unavailable gate')
    slots.reserved=lambda:min(4,len(remaining()))
    fix_transport.install(gate,NEW/'logs/aw-backoff')
    pending=[];active={};done={};failures=[]
    for c in plan['queue']:
        d=ROOT/'runs'/c['job']
        if d.exists():
            check((d/'outcome.json').is_file(),'incomplete job requires inspection '+d.name)
            done[d.name]=five.ex.verify(c,read(d/'outcome.json'))
        else:pending.append(c)
    def dispatch(c):
        check(not held() and not (OLD/'runs'/c['job']).exists(),'paused or duplicate')
        return five.ex.run_one(c)
    next_check=0;last_problem=None
    with ThreadPoolExecutor(max_workers=8) as pool:
        while True:
            for f in list(active):
                if not f.done():continue
                c=active.pop(f)
                try:
                    done[c['job']]=f.result()
                except Exception as exc:
                    save('HOLD',dict(job=c['job'],reason=type(exc).__name__))
                    print('INSPECT',c['job'],type(exc).__name__,str(exc)[:130],flush=True)
                    failures.append(c['job'])
            errors=[v for v in done.values() if v['status']=='error']
            severe=('401','403','quota','balance','route_mismatch','model_mismatch','identity_mismatch')
            if any(any(s in str(r.get('reason')) for s in severe) for r in errors) and not held():
                save('HOLD',dict(reason='provider integrity or budget',jobs=[e['job'] for e in errors]))
            old=remaining()
            # Leave legacy workers their full request capacity. Only start a new
            # task environment once at least one model slot can be used.
            ready=not held() and len(old)<4 and bool(pending) and len(old)+len(active)<8
            if ready and time.time()>=next_check:
                integrity()
                check(plan['code']==code() and read('experiment.json')==plan,'manifest drift')
                try:
                    proof=five.route()
                    save('last-route.json',proof)
                    last_problem=None
                except Exception as exc:
                    last_problem=type(exc).__name__
                    next_check=time.time()+60
                while not last_problem and pending and len(active)+len(old)<8 and not held():
                    c=pending.pop(0)
                    active[pool.submit(dispatch,c)]=c
            state='held' if held() else 'route_check' if last_problem else 'running' if active else (
                  'waiting_shared_slots' if old else 'needs_inspection' if errors or failures else 'complete')
            snap=dict(time=time.time(),pid=os.getpid(),status=state,old_active=old,old_reused=len(plan['legacy']),
                 active=[v['job'] for v in active.values()],waiting=[c['job'] for c in pending],errors=errors,
                 live_api=slots.live,queued_api=len(slots.waiters),legacy_api_reserved=slots.reserved(),
                 inspected=failures,finished=len(done),check_error=last_problem,paired_plan=digest(plan))
            save('progress.json',snap)
            if not active and (held() or (not pending and not old)):break
            if active:wait(active,timeout=4,return_when=FIRST_COMPLETED)
            else:time.sleep(4)
    print('END',state,len(done),len(errors),flush=True)

if __name__=='__main__':
    os.umask(0o077)
    check(ROOT==NEW and not held(),'bridge locked')
    with open('bridge.lock','a') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        plan=materialize(install())
        if sys.argv[1:]==['check']:
            verify(plan)
            locked('experiment.json',plan)
        elif sys.argv[1:]==['start']:
            check(read('experiment.json')==plan and read('preflight.json')['plan']==digest(plan),'not checked')
            save('last-route.json',five.route())
            print('START',os.getpid(),digest(plan),len(remaining()),flush=True)
            execute(plan)
        else:raise SystemExit(2)
