"""Four-process, paired frozen evaluation. No learning, publication, or retries."""
from pathlib import Path
import concurrent.futures,hashlib,json,os,signal,sqlite3,subprocess,sys,threading,time
R=Path(__file__).resolve().parent;ORIGIN=R.parent/'miniwob-20261105'
ARMS=['full','without_local','without_task']
def read(p):return json.loads(p.read_bytes())
def save(p,x):
    temp=p.with_suffix('.tmp');temp.write_text(json.dumps(x,ensure_ascii=False,indent=2),encoding='utf-8');temp.replace(p)
def jobs_for(tasks):
    return [(t,a) for i,t in enumerate(tasks) for a in ARMS[i%3:]+ARMS[:i%3]]
def accounting():
    if not (R/'budget.sqlite').exists():return []
    with sqlite3.connect('file:'+str(R/'budget.sqlite')+'?mode=ro',uri=True) as db:
        return [{'status':s,'calls':n,'cny':v} for s,n,v in db.execute('select status,count(*),sum(charge) from calls group by status')]
def main():
    assert not (R/'status.json').exists(),'No automatic rerun'
    auth=read(R/'authorization.json');assert auth['approved'] and auth['budget_cny']==100
    manifest=read(R/'manifest.json');tasks=manifest['tasks'];assert len(tasks)==len({t['id'] for t in tasks})==100
    frozen=read(R/'frozen-version.json');assert not set(frozen['training_tasks'])&{t['id'] for t in tasks}
    check=json.loads(subprocess.check_output(['node',str(ORIGIN/'runtime/cli.mjs'),'lock'],text=True))
    assert check['sha256']==frozen['runtime_sha256']
    configs={a:read(R/'configs'/(a+'.json')) for a in ARMS}
    assert configs['full']['collaboration_evolution']==configs['without_local']['collaboration_evolution']
    assert configs['without_local']['task_memory_enabled'] is False
    assert all(c['collaboration_learning']['enabled'] is False for c in configs.values())
    assert not any(e['kind']=='task' for e in configs['without_task']['collaboration_evolution']['experiences'])
    for kind in ['transport','controller']:
        d=R/'control'/kind;d.mkdir(parents=True,exist_ok=True)
        save(d/'settings.json',{'max_inflight':4});save(d/'health.json',{'consecutive_failures':0,'retry_at':0})
        for i in range(4):(d/f'slot-{i}.lock').touch()
    assets={}
    for t in tasks:
        asset=ORIGIN/'miniwob-frozen/miniwob/html/miniwob'/(t['name']+'.html')
        assets[t['name']]=hashlib.sha256(asset.read_bytes()).hexdigest()
    save(R/'task-assets.json',assets)
    for t in tasks:save(R/'configs'/(t['id']+'.json'),t)
    state={'status':'running','workers':4,'arms':ARMS,'per_arm':100,'episodes':300,'budget_cny':100,
        'started':time.time(),'frozen_version':frozen,'results':[]};save(R/'status.json',state)
    stop=threading.Event()
    def execute(job):
        task,arm=job;identity={'task_id':task['id'],'arm':arm}
        if stop.is_set() or (R/'USER-STOP.json').exists():return {**identity,'skipped':True}
        cfg=dict(configs[arm],task_id=task['id'],allow_live=True,budget_cny=3,monetary_limits_disabled=False,
            transport_gate_directory=str(R/'control/transport'),controller_gate_directory=str(R/'control/controller'),
            provider_hold_file=str(R/'provider-hold.json'),
            shared_budget={'path':str(R/'budget.sqlite'),'bucket':'ablation','total_limit_cny':100,'bucket_limit_cny':100})
        folder=R/'episodes'/task['id']/arm;folder.parent.mkdir(parents=True,exist_ok=True)
        configfile=folder.parent/(arm+'-config.json');save(configfile,cfg)
        started=time.time();timed_out=False
        with (folder.parent/(arm+'.log')).open('x') as log:
            p=subprocess.Popen([sys.executable,str(ORIGIN/'run_batch.py'),'worker',str(configfile),
                str(R/'configs'/(task['id']+'.json')),str(folder)],stdout=log,stderr=subprocess.STDOUT,start_new_session=True)
            try:code=p.wait(timeout=1200)
            except subprocess.TimeoutExpired:
                timed_out=True;os.killpg(p.pid,signal.SIGTERM)
                try:p.wait(timeout=5)
                except subprocess.TimeoutExpired:os.killpg(p.pid,signal.SIGKILL);p.wait()
                code=p.returncode
        result=read(folder/'result.json') if (folder/'result.json').exists() else {'error':'worker did not produce result'}
        delivery={'task_experience_deliveries':0,'local_memory_admissions':0}
        if (folder/'controller.json').exists():
            snapshot=read(folder/'controller.json')
            for e in snapshot.get('events',[]):
                if e.get('type')=='collaboration_exposure' and e.get('delivered'):delivery['task_experience_deliveries']+=1
                if e.get('type')=='memory_admitted':delivery['local_memory_admissions']+=1
        if timed_out or code or result.get('error'):stop.set()
        # Global/unknown budget stops must not be converted into a succession of failed test scores.
        if sum(row['cny'] for row in accounting())>=98.8:stop.set()
        return {**result,**identity,**delivery,'exit_code':code,'timed_out':timed_out,'worker_pid':p.pid,'started':started,'finished':time.time()}
    try:
        with concurrent.futures.ThreadPoolExecutor(max_workers=4) as pool:
            futures=[pool.submit(execute,j) for j in jobs_for(tasks)]
            for f in concurrent.futures.as_completed(futures):
                state['results'].append(f.result());state['accounting']=accounting();save(R/'status.json',state)
        state['status']='stopped' if stop.is_set() or any(r.get('skipped') for r in state['results']) else 'completed'
    except Exception as e:stop.set();state.update(status='stopped',error=str(e));raise
    finally:state['finished']=time.time();state['accounting']=accounting();save(R/'status.json',state)
if __name__=='__main__':main()
