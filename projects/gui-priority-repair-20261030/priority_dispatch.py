"""Finite repair queue: YZ and strongest baseline first, shared 30 slots."""
from pathlib import Path
import collections,fcntl,hashlib,json,os,shutil,sqlite3,subprocess,time
R=Path(__file__).resolve().parent;P=R.parent
PY=P/'opencua-baseline-516-20261026/osworld-repair2/.venv/bin/python'
def read(p):
    try:return json.loads(p.read_text())
    except (OSError,ValueError):return {}
def save(p,v):
    p.parent.mkdir(parents=True,exist_ok=True);tmp=p.with_suffix('.tmp');tmp.write_text(json.dumps(v,ensure_ascii=False,indent=2));tmp.replace(p)
def identity(pid):
    try:
        parts=Path('/proc',str(pid),'stat').read_text().rsplit(')',1)[1].split()
        return int(parts[19]) if parts[0] not in ('Z','X') else None
    except (OSError,ValueError):return None
def live(row):return row.get('start_ticks') is not None and identity(row.get('pid'))==row['start_ticks']
def external_jobs():
    result=[]
    for proc in Path('/proc').iterdir():
        if not proc.name.isdigit() or identity(proc.name) is None:continue
        try:args=(proc/'cmdline').read_bytes().decode().split('\0')
        except (OSError,UnicodeError):continue
        paths=[x for x in args if x.startswith(str(P)+'/') and x.endswith('/run_job.py')]
        if not paths or '--job' not in args:continue
        try:
            job=read(Path(paths[0]).parent/'jobs.json')[int(args[args.index('--job')+1])]
            result.append(dict(pid=int(proc.name),benchmark=job['benchmark'],task=job['task'],preflight='--preflight' in args))
        except (KeyError,IndexError,TypeError,ValueError):continue
    return result
def make_jobs():
    plan=read(R/'RERUN_PLAN.json');releases=read(R/'build.json')['releases'];bykind={r['kind']:r for r in releases};jobs=[];seen=set()
    for group in ['startup_or_transport','http_completion_validation','form_capture_affected','time_limit_stops','budget_stops_or_holds']:
        for item in plan[group]:
            key=(item['method'],item['benchmark'],str(item['task']))
            if key in seen:continue
            seen.add(key);method,b,task=key;kind='YZ' if method=='YZ' else 'bare' if method=='bare' else 'baselines'
            release=bykind[kind];root=Path(release['root']);arm='suz' if method=='YZ' else 'opencua_baseline' if method=='bare' else method
            index=next(i for i,j in enumerate(read(root/'jobs.json')) if j['benchmark']==b and j['task']==task and (kind!='baselines' or j['arm']==arm))
            envroot=root/'environments'/b
            if kind=='baselines':envroot/=arm
            jobs.append(dict(method=method,benchmark=b,task=task,arm=arm,kind=kind,root=str(root),campaign=release['campaign'],job=index,
                output=str(envroot/'runs'/arm/task),config=str(envroot/'model-config.json'),reason=group,stage='pending'))
    order={'YZ':0,'vlaa_gui':1,'asm':2,'agent_s1_fixed':3,'bare':4}
    jobs.sort(key=lambda j:(order[j['method']],j['reason']=='budget_stops_or_holds',j['benchmark'],j['task']))
    return jobs
def remaining(j):
    bucket=j['benchmark']+'/'+j['arm']+'/'+j['task']
    with sqlite3.connect('file:'+str(Path(j['campaign'])/'accounting/budget.sqlite')+'?mode=ro',uri=True,timeout=30) as db:
        limits=dict(db.execute('select name,amount from limits'))
        charge=db.execute('select coalesce(sum(charge),0) from calls where bucket=?',(bucket,)).fetchone()[0]
        total=db.execute('select coalesce(sum(charge),0) from calls').fetchone()[0]
    cfg=read(Path(j['config']));reserve=(cfg['max_input_tokens']*cfg['input_cny_per_million']+cfg.get('max_billable_output_tokens',cfg['max_output_tokens'])*cfg['output_cny_per_million'])/1e6
    return min(limits['bucket:'+bucket]-charge,limits['total']-total),reserve
def ready(j):
    root=Path(j['root']);gate=read(root/'gates'/(j['benchmark']+'.json'))
    if not gate.get('passed'):return False
    if j['kind']=='baselines':
        receipt=Path(gate.get('receipt','/missing'))
        return receipt.is_relative_to(root) and (read(receipt/'result.json').get('passed') or read(receipt/'deployment.json').get('stage')=='preflight_passed')
    return gate.get('release_sha256')==hashlib.sha256((root/'release-lock.json').read_bytes()).hexdigest()
def comparison(state):
    rows=read(P/'five-method-score-audit-20261030-133934/rows-final.json');lookup={(j['method'],j['benchmark'],j['task']):j for j in state['jobs']}
    summaries={};evaluated=[]
    for old in rows:
        j=lookup.get((old['method'],old['benchmark'],old['task']));source=Path(old['source']) if old.get('source') else None
        if j and j['stage'] in ('scored','budget_held','engineering_failure') and (Path(j['output'])/'result.json').exists():source=Path(j['output'])
        result=read(source/'result.json') if source else {};score=result.get('official_score',old.get('corrected_score',old.get('score')))
        status=str(result.get('agent_status',old.get('status',''))).lower();error=result.get('error') or result.get('grading_error')
        stopped=bool(error or any(t in status for t in ['budget','reserve next','wall-time limit','outer_worker_timeout','transport failed']))
        normal=isinstance(score,(int,float)) and (score==1 or not stopped and not old.get('audit_stop'))
        if j and j['stage']=='scored':normal=not stopped and isinstance(score,(int,float))
        evaluated.append(dict(method=old['method'],benchmark=old['benchmark'],task=old['task'],score=score,normal=normal,source=str(source),repair_stage=j['stage'] if j else None))
    for method in sorted({x['method'] for x in evaluated}):
        summaries[method]={}
        for b in ['osworld','webarena_verified']:
            group=[x for x in evaluated if x['method']==method and x['benchmark']==b];normal=[x for x in group if x['normal']]
            success=sum(x['score']==1 for x in group)
            summaries[method][b]=dict(success=success,normal_scored=len(normal),success_over_normal_pct=round(100*sum(x['score']==1 for x in normal)/len(normal),2) if normal else None,
                fixed_cohort=50,success_over_50_pct=success*2)
    save(R/'comparison.json',dict(time=time.time(),summary=summaries,rows=evaluated,provisional=True))
def main():
    lock=(R/'dispatch.lock').open('a');fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
    for name in ['baseline-tests','yz-tests','budget-regression','form-official-tests']:
        assert read(R/(name+'.json')).get('passed'),name
    state=read(R/'queue-state.json') or dict(started=time.time(),jobs=make_jobs())
    (R/'logs').mkdir(exist_ok=True);(R/'task-temporary').mkdir(exist_ok=True)
    children={}
    while True:
        for i,j in enumerate(state['jobs']):
            if j['stage']!='running' or live(j):continue
            if i in children:
                child,log=children.pop(i);child.poll();log.close()
            out=Path(j['output']);result=read(out/'result.json');worker=read(out/'worker-status.json');deploy=read(out/'deployment.json')
            error=result.get('error') or result.get('grading_error') or worker.get('error') or deploy.get('error');score=result.get('official_score');status=str(result.get('agent_status',''))
            stage='engineering_failure' if error or not isinstance(score,(float,int)) else 'scored'
            if 'budget' in status.lower() or 'reserve next' in status.lower():stage='budget_held'
            j.update(stage=stage,score=score,error=error,agent_status=status,finished=time.time())
        # One clean retry on the independently validated frame-reader repair.
        # Preserve the failed attempt; no screenshot/actions/answers are reused.
        repair=read(R/'frame-preflight.json')
        if repair.get('passed'):
            for j in state['jobs']:
                if j['stage']!='engineering_failure' or j['method']!='YZ' or j['benchmark']!='osworld' or j.get('frame_repair_applied'):continue
                old=read(Path(j['output'])/'result.json')
                if old.get('model_requests')!=0 or old.get('executed_batches')!=0 or 'VM frame read failed' not in str(old.get('error','')):continue
                previous={k:j.get(k) for k in ['root','output','error','started','finished']};newroot=Path(repair['root'])
                j.update(root=str(newroot),campaign=str(newroot),config=str(newroot/'environments/osworld/model-config.json'),
                    output=str(newroot/'environments/osworld/runs/suz'/j['task']),stage='pending',frame_repair_applied=True,previous_attempt=previous)
                for k in ['pid','start_ticks','started','finished','error','score']:j.pop(k,None)
        forms=read(R/'form-repair-build.json')
        if forms.get('passed'):
            targets={x['kind']:x for x in forms['releases']}
            for j in state['jobs']:
                if j['benchmark']!='webarena_verified' or j['task'] not in ('690','693') or j.get('form_repair_applied'):continue
                if j['stage']=='running' or j.get('score')==1:continue
                target=targets[j['kind']];newroot=Path(target['root']);envroot=newroot/'environments/webarena_verified'
                if j['kind']=='baselines':envroot/=j['arm']
                previous={k:j.get(k) for k in ['root','output','error','started','finished','score']}
                j.update(root=str(newroot),campaign=target['campaign'],config=str(envroot/'model-config.json'),output=str(envroot/'runs'/j['arm']/j['task']),
                    stage='pending',form_repair_applied=True,previous_form_attempt=previous)
                for k in ['pid','start_ticks','started','finished','error','score']:j.pop(k,None)
        external=external_jobs();counts=collections.Counter(j['benchmark'] for j in external)
        slots=max(0,30-len(external));mem=int(next(l.split()[1] for l in Path('/proc/meminfo').read_text().splitlines() if l.startswith('MemAvailable:')))/1024**2
        # Verify one live run per method early, then prioritize YZ / VLAA.
        served={j['method'] for j in state['jobs'] if j.get('started')}
        first={}
        for i,j in enumerate(state['jobs']):
            if j['method']!='bare' and j['method'] not in served and j['stage']=='pending' and counts[j['benchmark']]<15 and ready(j):first.setdefault(j['method'],i)
        order=sorted(range(len(state['jobs'])),key=lambda i:(i not in first.values(),state['jobs'][i].get('admission_priority',i)))
        for i in order:
            j=state['jobs'][i]
            if slots<=0 or mem<40 or shutil.disk_usage(R).free/1024**3<40 or (R/'STOP').exists():break
            if j['stage']!='pending' or counts[j['benchmark']]>=15:continue
            if not ready(j):j['waiting_for']='current release real-environment preflight';continue
            j.pop('waiting_for',None)
            if j['method']=='bare':
                if any(x['method']!='bare' and x['stage'] in ('pending','running') for x in state['jobs']):continue
                # Bare repair requires its own real environment readiness receipt.
                if not read(R/'bare-preflight.json').get('passed'):continue
            available,reserve=remaining(j);j['remaining_cny']=available
            if available<reserve:j.update(stage='budget_held',error='Cumulative budget insufficient for next reservation');continue
            root=Path(j['root']);assert not Path(j['output']).exists(),'Never overwrite prior attempts'
            env=dict(os.environ,PATH=str(PY.parent)+':'+os.environ['PATH'],CUDA_VISIBLE_DEVICES='',NVIDIA_VISIBLE_DEVICES='void',OPENBLAS_NUM_THREADS='1',OMP_NUM_THREADS='1',
                TMPDIR=str(R/'task-temporary'),TMP=str(R/'task-temporary'),TEMP=str(R/'task-temporary'),PYTHONPATH=str(P/'private-network-ipam-r7-20261028'),SUZ_PRIVATE_IPAM='1')
            interpreter=P/'opencua-baseline-516-20261026/webarena_verified/.venv/bin/python' if j['benchmark']=='webarena_verified' else PY
            log=(R/'logs'/(str(i)+'.log')).open('a');child=subprocess.Popen([str(interpreter),'-u',str(root/'run_job.py'),'--job',str(j['job'])],cwd=root,env=env,stdin=subprocess.DEVNULL,stdout=log,stderr=log,start_new_session=True)
            j.update(stage='running',pid=child.pid,start_ticks=identity(child.pid),started=time.time());children[i]=(child,log);slots-=1;counts[j['benchmark']]+=1
            save(R/'queue-state.json',state)
        save(R/'queue-state.json',state);comparison(state)
        save(R/'status.json',dict(time=time.time(),groups={m:dict(collections.Counter(j['stage'] for j in state['jobs'] if j['method']==m)) for m in ['YZ','vlaa_gui','asm','agent_s1_fixed','bare']},
            total_live=len(external),benchmark_live=dict(counts),max_active=30,per_benchmark=15,memory_available_gib=round(mem,1),priority=['YZ','vlaa_gui','asm','agent_s1_fixed','bare']))
        if not any(j['stage'] in ('pending','running') for j in state['jobs']):
            # Resume the previously authorized bare campaign only after this
            # finite repair queue drains; never remove a subsequently changed STOP.
            resume=read(R/'bare-admission-resume.json');stop=P/'opencua-matched100-20261030/STOP'
            if stop.exists() and hashlib.sha256(stop.read_bytes()).hexdigest()==resume.get('expected_stop_sha256'):
                stop.unlink();save(R/'history/bare-admission-resumed.json',dict(time=time.time(),reason='Priority repair queue drained'))
            break
        time.sleep(30)
if __name__=='__main__':main()
