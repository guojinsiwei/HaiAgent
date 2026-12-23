"""One paid trial per arm and task. Evaluation is separate from development."""
from env_pair import *
from work import prepare,extract,dispatch
from delta2_evo.deployment import gate
from delta2_evo.datasets.build import digest
from concurrent.futures import wait, FIRST_COMPLETED
from urllib.error import URLError
import pair_solver, metrics, fcntl, threading, traceback
ARMS=('delta','r43')
DATASET='86723674f04e4209ac479d0fb75d9d9f44b4377e'
RUN=ROOT/'runs'
grading_slots=threading.BoundedSemaphore(4)
def lock_batch():
    rows=READ(ROOT/'environments.json')
    if len(rows)!=12 or len({r['task'] for r in rows})!=12:raise ValueError('cohort changed')
    if 'PAIR_MOCK_OK' not in (ROOT/'probe1.log').read_text():raise RuntimeError('arm probes')
    for r in rows:
        t=r['task']
        base=ROOT/'baseline'/t
        pre=READ(base/'official.json')
        if (materialize(r)!=r or READ(base/'ok.json')!=r or pre['score']!=0 or
            pre['tests']['PASS_TO_PASS'][1] or pre['tests']['FAIL_TO_PASS'][1]<1 or
            READ(ROOT/'prep'/t/'ok.json')['image']!=r['image']):raise RuntimeError('invalid task '+t)
    files=['env_pair.py','work.py','run.py','pair_solver.py','pair-check.mjs','pair-loader.mjs','metrics.py',
           'delta2_evo/deployment/gate.py','delta2_evo/deployment/reviewer.py','delta2_evo/deployment/launch.py',
           'delta2_evo/infra/responses.mjs','delta2_evo/infra/stream.mjs','parser/env.sh']
    protocol=dict(benchmark='SWE-bench Verified',revision=DATASET,arms=pair_solver.SOURCES,
                  jobs=rows,worker=pair_solver.WORKER,slots=8,api_slots=4,per_arm=4,grader_slots=4,
                  model=gate.MODEL,endpoint=gate.ENDPOINT,peer=gate.PEER,reasoning='low',fallback=False,
                  limit=dict(solver_sec=7200,requests=400,tools=600,estimated_cny=50,grader_sec=3000),
                  online_learning=False,attempt_limit=1,hashes={n:sha(ROOT/n) for n in files})
    return rows,protocol,digest(protocol)

def report(verbose=False):
    rows=[]; states={}
    for f in sorted(RUN.glob('*/*/job.json')):
        p=f.parent
        phase=READ(p/'phase.json').get('phase') if (p/'phase.json').is_file() else 'creating'
        r=metrics.measure(p/'audit')
        r.update(task=p.parent.name,arm=p.name,phase=phase)
        if phase!='scored':r['score']=None
        rows.append(r)
        states[p.parent.name+'/'+p.name]=phase
        if verbose:print(r['task'],r['arm'],phase,r['score'],r['requests'],r['settled'],r['tokens'],r['last_critic_accepted'])
    summary=metrics.summarize(rows)
    if verbose:
        print('paired',len(summary['paired_tasks']),'joint',len(summary['joint_tasks']))
        for a,v in summary['arms'].items():
            print(a,{k:v[k] for k in ('attempts','scored','passed','tokens','known_tokens_all_attempts','versions')})
    return dict(at=time.time(),states=states,rows=rows,**summary)

def snapshot(final=False):
    try:save(ROOT/'summary.json',report())
    except Exception:
        traceback.print_exc()
        if final:raise

def put(path,phase,**kw):
    save(path/'phase.json',dict(phase=phase,time=time.time(),**kw))
    print(time.strftime('%F %T'),path.parent.name,path.name,phase,kw,flush=True)

def execute(row,arm,exp):
    t=row['task']
    d=RUN/t/arm
    d.mkdir(parents=True)
    audit=d/'audit';audit.mkdir()
    job=pair_solver.job_for(exp,t,arm)
    save(d/'job.json',job)
    phase='preparing'
    try:
        put(d,phase)
        if prepare(row,d)!=READ(ROOT/'prep'/t/'ok.json'):raise RuntimeError('changed checkout')
        if (ROOT/'HOLD').exists():
            put(d,'held');return 'held'
        phase='solving'
        put(d,phase)
        def solve(spec):
            return pair_solver.solve(job=job,spec=spec,directory=audit)
        dispatch(row,d,job,solve)
        phase='extracting'
        put(d,phase)
        extract(row,d)
        with grading_slots:
            phase='grading'
            put(d,phase)
            result=grade(row,audit,d/'model.patch')
        put(d,'scored',score=result['score'],patch=sha(d/'model.patch'))
        return 'scored'
    except Exception as error:
        (d/'failure.txt').write_text(traceback.format_exc())
        put(d,'interrupted',where=phase,error=type(error).__name__)
        return 'interrupted'

def main():
    if (ROOT/'HOLD').exists() or RUN.exists():raise RuntimeError('hold or prior launch')
    rows,protocol,exp=lock_batch()
    save(ROOT/'protocol.json',dict(experiment=exp,**protocol))
    for n in range(6):
        try:
            proof=gate.verify()
            break
        except (URLError, OSError):
            if n==5:raise
            time.sleep(2**n)
    save(ROOT/'route.json',proof)
    print('verified',proof,exp,flush=True)
    RUN.mkdir()
    pending={a:list(rows) for a in ARMS}
    active={};done={}
    with ThreadPoolExecutor(8) as pool:
        while active or any(pending.values()):
            if not (ROOT/'HOLD').exists():
                for _ in range(4):
                    for a in ARMS:
                        if pending[a] and sum(k[0]==a for k in active.values())<4:
                            row=pending[a].pop(0)
                            active[pool.submit(execute,row,a,exp)]=(a,row['task'])
            save(ROOT/'dispatch.json',dict(time=time.time(),pid=os.getpid(),experiment=exp,
                 active=list(active.values()),finished=done,waiting={k:[r['task'] for r in v] for k,v in pending.items()}))
            snapshot()
            if not active:break
            for f in wait(active,timeout=25,return_when=FIRST_COMPLETED).done:
                a,t=active.pop(f)
                done[a+'/'+t]=f.result()
    save(ROOT/'dispatch.json',dict(time=time.time(),pid=os.getpid(),experiment=exp,active=[],finished=done,
        waiting={k:[r['task'] for r in v] for k,v in pending.items()},status='finished' if len(done)==24 else 'held'))
    snapshot(True)
    print('BATCH_COMPLETE',len(done),flush=True)
if __name__=='__main__':
    os.umask(0o077)
    if sys.argv[1:]==['status']:report(True)
    elif sys.argv[1:]==['dispatch'] and __debug__:
        with open(ROOT/'dispatch.lock','a') as lock:
            fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
            main()
    else:raise ValueError('status or dispatch')
