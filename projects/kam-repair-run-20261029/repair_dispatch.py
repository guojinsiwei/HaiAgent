"""Finite engineering rerun queue. Shared original budget, CPU, no GPT automation."""
from pathlib import Path
import collections,fcntl,json,os,shutil,sqlite3,subprocess,time
N=Path(__file__).resolve().parent;P=N.parent;MAIN=P/'kam-matched100-20261029';OLD=P/'suz-two-bench-unbounded-20261027'
PY=P/'opencua-baseline-516-20261026/osworld-repair2/.venv/bin/python'
def read(p,default=None):
    try:return json.loads(p.read_text())
    except (OSError,ValueError):return {} if default is None else default
def save(p,x):
    tmp=p.with_suffix('.tmp');tmp.write_text(json.dumps(x,indent=2));tmp.replace(p)
def identity(pid):
    try:
        s=Path('/proc',str(pid),'stat').read_text().rsplit(')',1)[1].split()
        return int(s[19]) if s[0] not in ('Z','X') else None
    except (OSError,ValueError):return None
def alive(r):return r.get('stage')=='running' and r.get('start_ticks') is not None and identity(r.get('pid'))==r['start_ticks']
def remaining(j):
    with sqlite3.connect('file:'+str(MAIN/'accounting/budget.sqlite')+'?mode=ro',uri=True,timeout=15) as db:
        bucket=j['benchmark']+'/suz/'+j['task']
        cap=db.execute('select amount from limits where name=?',('bucket:'+bucket,)).fetchone()[0]
        total=db.execute("select amount from limits where name='total'").fetchone()[0]
        assert cap==8 and total==800
        return cap-db.execute('select coalesce(sum(charge),0) from calls where bucket=?',(bucket,)).fetchone()[0],total-db.execute('select coalesce(sum(charge),0) from calls').fetchone()[0]
def classify(r):
    score=r.get('official_score');s=str(r.get('agent_status',''));error=r.get('error') or r.get('grading_error')
    if 'budget' in s or 'reserve next' in s:return 'budget_held'
    if error or any(x in s for x in ('token bound','protocol','transport failed','controller unavailable','controller exited','checkpoint unavailable')):return 'engineering_failure'
    return 'scored' if isinstance(score,(int,float)) else 'engineering_failure'
def main():
    f=(N/'repair-dispatch.lock').open('a');fcntl.flock(f,fcntl.LOCK_EX|fcntl.LOCK_NB)
    from release_gate import verify
    release=verify()
    assert read(N/'preflight-logs/web-container-regression.json').get('passed')
    for b in ('osworld','webarena_verified'):
        gate=read(N/'gates'/(b+'.json'));assert gate.get('passed') and gate['release_sha256']==release['release_sha256']
    plan=read(N/'repair-plan.json');jobs=read(N/'jobs.json');selected={str(r['job']):r for r in plan['selected']}
    state=read(N/'queue-state.json') or {'started':time.time(),'rows':{k:{'stage':'pending'} for k in selected}}
    children={};save(N/'queue-state.json',state)
    while True:
        for k,r in list(state['rows'].items()):
            if r['stage']=='running' and not alive(r):
                if k in children:proc,log=children.pop(k);proc.poll();log.close()
                j=jobs[int(k)];path=N/'environments'/j['benchmark']/'runs/suz'/j['task']/'result.json';result=read(path)
                state['rows'][k]={**r,'stage':classify(result),'score':result.get('official_score'),
                    'agent_status':result.get('agent_status'),'result':str(path),'finished':time.time()}
        mq=read(MAIN/'queue-state.json').get('rows',{});oq=read(OLD/'queue-state.json').get('rows',{})
        active=sum(alive(r) for r in state['rows'].values());mainactive=sum(alive(r) for r in mq.values());oldactive=sum(alive(r) for r in oq.values())
        maincap=read(MAIN/'control/concurrency.json').get('max_active',30)
        reserved_main=max(mainactive,maincap if any(r.get('stage')=='pending' for r in mq.values()) else mainactive)
        slots=max(0,min(30-reserved_main-active,48-mainactive-oldactive-active))
        mem=int(next(l for l in Path('/proc/meminfo').read_text().splitlines() if l.startswith('MemAvailable:')).split()[1])/1024**2
        disk=shutil.disk_usage(N).free/1024**3
        held=any((p/'control/provider-hold.json').exists() for p in (MAIN,OLD,N))
        for k,r in list(state['rows'].items()):
            if slots<=0 or held or mem<32 or disk<30 or (N/'STOP').exists():break
            if r['stage']!='pending':continue
            j=jobs[int(k)];prior=read(Path(selected[k]['prior_result']));mr=mq.get(k,{})
            if isinstance(prior.get('official_score'),(int,float)) and prior['official_score']>=1:
                state['rows'][k]={'stage':'skipped_passed','score':prior['official_score']};continue
            if alive(mr):continue
            room,total=remaining(j);reserve=(1000000*.8+131072*2.8)/1e6
            if min(room,total)<reserve:
                state['rows'][k]={'stage':'budget_held','remaining_cny':room,'required_reservation_cny':reserve};continue
            out=N/'environments'/j['benchmark']/'runs/suz'/j['task'];assert not out.exists(),'Never overwrite repair attempt'
            env=dict(os.environ,PATH=str(PY.parent)+':'+os.environ.get('PATH',''),CUDA_VISIBLE_DEVICES='',NVIDIA_VISIBLE_DEVICES='void',OPENBLAS_NUM_THREADS='1',OMP_NUM_THREADS='1')
            if j['benchmark']=='webarena_verified':env.update(PYTHONPATH=str(P/'private-network-ipam-r7-20261028'),SUZ_PRIVATE_IPAM='1')
            log=(N/'logs'/(k+'.log')).open('a')
            proc=subprocess.Popen([str(PY),'-u',str(N/'run_job.py'),'--job',k],cwd=N,env=env,stdout=log,stderr=log,start_new_session=True)
            state['rows'][k]={'stage':'running','pid':proc.pid,'start_ticks':identity(proc.pid),'started':time.time(),
                'benchmark':j['benchmark'],'task':j['task'],'prior_attempt':selected[k]['prior_result'],'remaining_before_cny':room}
            children[k]=(proc,log);slots-=1;active+=1;save(N/'queue-state.json',state)
        save(N/'queue-state.json',state)
        save(N/'status.json',{'time':time.time(),'stages':dict(collections.Counter(r['stage'] for r in state['rows'].values())),
            'active':sum(alive(r) for r in state['rows'].values()),'main_active':mainactive,'combined_limit':30,'provider_hold':held,
            'budget':'Original shared 800 CNY / original 8 CNY per task; all historical charges retained','cpu_only':True})
        if all(r['stage'] not in ('pending','running') for r in state['rows'].values()):
            cfg=read(MAIN/'control/concurrency.json');prior=read(N/'history/main-concurrency.json')
            if cfg.get('max_active')==26 and prior.get('max_active')==30:
                cfg['max_active']=30;save(MAIN/'control/concurrency.json',cfg)
            break
        time.sleep(5)
if __name__=='__main__':main()
