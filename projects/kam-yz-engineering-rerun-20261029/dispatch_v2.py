"""One repair attempt per selected task; combined old/new concurrency remains 30."""
from pathlib import Path
import collections,fcntl,importlib.util,json,os,shutil,sqlite3,subprocess,time
N=Path(__file__).resolve().parent;P=N.parent
PY=P/'opencua-baseline-516-20261026/osworld-repair2/.venv/bin/python'
def read(p):
    try:return json.loads(p.read_text())
    except (OSError,ValueError):return {}
def save(p,v):
    t=p.with_suffix('.tmp');t.write_text(json.dumps(v,indent=2));t.replace(p)
def identity(pid):
    try:
        v=Path('/proc',str(pid),'stat').read_text().rsplit(')',1)[1].split()
        return int(v[19]) if v[0] not in ('Z','X') else None
    except (OSError,ValueError):return None
def live(r):return r.get('start_ticks') is not None and identity(r.get('pid'))==r['start_ticks']
def foreign_live(r):return any(live(p) for p in r['processes'])

def verify_worker_ready(root):
    """Check the exact OS worker prerequisite before admitting a release."""
    spec=importlib.util.spec_from_file_location('os_worker_ready_'+root.name,root/'environments/osworld/common.py')
    module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)
    return module.verify_ready()
def allowance(j,root=N):
    cfg=read(root/'environments'/j['benchmark']/'model-config.json')
    reserve=(cfg['max_input_tokens']*cfg['input_cny_per_million']+cfg['max_billable_output_tokens']*cfg['output_cny_per_million'])/1e6
    with sqlite3.connect('file:'+str(N/'accounting/budget.sqlite')+'?mode=ro',uri=True,timeout=120) as db:
        bucket=j['benchmark']+'/suz/'+j['task']
        cap=db.execute('select amount from limits where name=?',('bucket:'+bucket,)).fetchone()[0]
        total=db.execute("select amount from limits where name='total'").fetchone()[0]
        expected=read(N/'control/task-budget-overrides.json').get(bucket,8)
        if j['benchmark']=='webarena_verified':
            overrides=root/'control/task-budget-overrides.json'
            assert overrides.is_file() and not overrides.is_symlink(),'Web budget overrides must be a regular file visible inside /control'
            assert read(overrides).get(bucket,8)==expected,'Web worker budget differs from authorized scheduler budget'
        assert cap==expected and total==800
        room=cap-db.execute('select coalesce(sum(charge),0) from calls where bucket=?',(bucket,)).fetchone()[0]
        totalroom=total-db.execute('select coalesce(sum(charge),0) from calls').fetchone()[0]
    return min(room,totalroom),reserve
def main():
    lock=(N/'dispatch.lock').open('a');fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
    from release_gate import verify
    release=verify()
    for b in ['osworld','webarena_verified']:
        gate=read(N/'gates'/(b+'.json'));assert gate.get('passed') and gate['release_sha256']==release['release_sha256']
    assert read(N/'preflight-logs/web-container-regression.json').get('passed')
    selected=read(N/'rollout-plan.json')['selected'];jobs=read(N/'jobs.json');foreign=read(N/'foreign-workers.json')
    state=read(N/'queue-state.json') or {'started':time.time(),'rows':{str(r['job']):{'stage':'pending','benchmark':r['benchmark'],'task':r['task'],'reason':r['reason']} for r in selected}}
    routes=read(N/'control/retry-routes.json').get('rows',[])
    by_job={str(r['job']):r for r in selected}
    for route in routes:by_job[str(route['job'])]=route
    selected=sorted(by_job.values(),key=lambda r:(r.get('priority',0),r['reason'] not in ['engineering_retry','historical_protocol_retry'],r['job']))
    for root in {Path(r.get('release_root',str(N))) for r in selected}:
        spec=importlib.util.spec_from_file_location('gate_'+root.name,root/'release_gate.py')
        module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)
        verified=module.verify()
        for b in ['osworld','webarena_verified']:
            gate=read(root/'gates'/(b+'.json'))
            assert gate.get('passed') and gate['release_sha256']==verified['release_sha256']
        verify_worker_ready(root)
    assert set(state['rows'])==set(by_job),'Queue and authorized routes differ'
    children={}
    while True:
        oldlive=[r for r in foreign if foreign_live(r)]
        for key,row in state['rows'].items():
            if row['stage']=='running' and not live(row):
                if key in children:
                    proc,log=children.pop(key);proc.poll();log.close()
                out=Path(row.get('release_root',str(N)))/'environments'/row['benchmark']/'runs/suz'/row['task'];result=read(out/'result.json')
                score=result.get('official_score');status=str(result.get('agent_status',''))
                category='scored' if isinstance(score,(int,float)) else 'engineering_failure'
                if 'budget' in status or 'reserve next' in status:category='budget_held'
                row.update(stage=category,score=score,agent_status=status,result=str(out/'result.json'),finished=time.time())
        cfg=read(N/'control/concurrency.json');active=[r for r in state['rows'].values() if r['stage']=='running' and live(r)]
        counts=collections.Counter(r['benchmark'] for r in active+oldlive);slots=max(0,cfg['max_active']-len(active)-len(oldlive))
        held=any(Path(read(N/'environments'/b/'model-config.json').get('provider_hold_file',str(N/'control/provider-hold.json'))).exists() for b in ['osworld','webarena_verified'])
        memory=int(next(l for l in Path('/proc/meminfo').read_text().splitlines() if l.startswith('MemAvailable:')).split()[1])/1024**2
        disk=shutil.disk_usage(N).free/1024**3
        for item in selected:
            key=str(item['job']);row=state['rows'][key];b=row['benchmark']
            if slots<=0 or held or (N/'STOP').exists() or memory<32 or disk<30:break
            if row['stage']!='pending' or counts[b]>=cfg[b] or any(r['job']==item['job'] for r in oldlive):continue
            # Recheck late results: an old attempt may pass during shutdown.
            result=read(Path(item['prior_directory'])/'result.json')
            if isinstance(result.get('official_score'),(int,float)) and result['official_score']>=1:
                row.update(stage='preserved_pass',result=str(Path(item['prior_directory'])/'result.json'));continue
            root=Path(row.get('release_root',str(N)))
            room,reserve=allowance(jobs[int(key)],root)
            if room+1e-12<reserve:row.update(stage='budget_held',remaining_cny=room,required_reservation_cny=reserve);continue
            out=root/'environments'/b/'runs/suz'/row['task'];assert not out.exists(),'Attempt directory already exists'
            temporary=root/'control/task-temporary';temporary.mkdir(parents=True,exist_ok=True)
            env=dict(os.environ,TMPDIR=str(temporary),TMP=str(temporary),TEMP=str(temporary),PATH=str(PY.parent)+':'+os.environ.get('PATH',''),CUDA_VISIBLE_DEVICES='',NVIDIA_VISIBLE_DEVICES='void',OPENBLAS_NUM_THREADS='1',OMP_NUM_THREADS='1')
            if b=='webarena_verified':env.update(PYTHONPATH=str(P/'private-network-ipam-r7-20261028'),SUZ_PRIVATE_IPAM='1')
            log=(root/'logs'/(key+'.log')).open('a');proc=subprocess.Popen([str(PY),'-u',str(root/'run_job.py'),'--job',key],cwd=root,env=env,stdin=subprocess.DEVNULL,stdout=log,stderr=log,start_new_session=True)
            row.update(stage='running',pid=proc.pid,start_ticks=identity(proc.pid),started=time.time(),remaining_before_cny=room)
            children[key]=(proc,log);counts[b]+=1;slots-=1;save(N/'queue-state.json',state)
        save(N/'queue-state.json',state)
        save(N/'status.json',{'time':time.time(),'groups':{b:dict(collections.Counter(r['stage'] for r in state['rows'].values() if r['benchmark']==b)) for b in ['osworld','webarena_verified']},
            'new_active':sum(r['stage']=='running' and live(r) for r in state['rows'].values()),'foreign_active':len(oldlive),
            'target':cfg,'provider_hold':held,'memory_available_gib':round(memory,1),'disk_free_gib':round(disk,1),
            'source_release':release['release_sha256'],'cpu_only':True,'original_total_cny':800,'original_task_cny':8})
        if all(r['stage'] not in ['pending','running'] for r in state['rows'].values()) and not oldlive:break
        time.sleep(5)
if __name__=='__main__':main()
