"""Eight screenshot-only episodes, four isolated processes, one 20 CNY budget."""
from pathlib import Path
import concurrent.futures,hashlib,json,os,subprocess,sys,time,threading
R=Path(__file__).resolve().parent
B=Path('/data/share/lizh639/gui-seed-selection-20261030/environments/osworld/yz')
NODE=str(B/'.venv/bin/node')
def save(p,x):p.write_text(json.dumps(x,ensure_ascii=False,indent=2),encoding='utf-8')
def cli(*args):return json.loads(subprocess.check_output([NODE,str(R/'runtime/cli.mjs'),*args],text=True))
def worker(configfile,jobfile,out):
    sys.path[:0]=[str(R/'deps'),str(R/'runtime/yz_source'),str(B/'OSWorld')]
    from python.suz_agent import SUZAgent
    from python.miniwob_adapter import MiniwobEnvironment
    from python.run_osworld import run_task
    from python.collaboration_learning import _bytes
    cfg=json.loads(Path(configfile).read_bytes());job=json.loads(Path(jobfile).read_bytes());out=Path(out);out.mkdir(exist_ok=False)
    save(out/'run-config.json',cfg);env=None;agent=None
    try:
        env=MiniwobEnvironment(job['name'],job['seed']);agent=SUZAgent(cfg,out,node=NODE)
        task={'id':job['id'],'instruction':''}
        result=run_task(agent,env,task,out);save(out/'task.json',task)
        (out/'batch-source.json').write_bytes(_bytes(json.loads((out/'controller.json').read_bytes())))
        return result
    finally:
        if agent:agent.close()
        if env:env.close()

def main():
    assert str(R)=='/data/share/lizh639/jz-live-validation-20261104/miniwob-20261105'
    auth=json.loads((R/'authorization.json').read_bytes());assert auth['budget_cny']==20 and auth['approved']
    assert json.loads((R/'smoke.json').read_bytes())['passed']
    statefile=R/'status.json';assert not statefile.exists(),'No automatic restart'
    for kind in ['transport','controller']:
        d=R/'control'/kind;d.mkdir(parents=True,exist_ok=True)
        save(d/'settings.json',{'max_inflight':4});save(d/'health.json',{'consecutive_failures':0,'retry_at':0})
        for i in range(4):(d/f'slot-{i}.lock').touch()
    lock=cli('lock');cli('init','--registry',str(R/'registry'),'--main-workflow','yes')
    baseline=cli('runtime-config','--registry',str(R/'registry'),'--mode','enforce')['config']
    cfg=json.loads((R.parent/'fast-batch-20261105/model-config-r2.json').read_bytes())
    for k in ['api_key','provider_key_file','collaboration_registry','collaboration_learning']:cfg.pop(k,None)
    cfg.update(allow_live=True,budget_cny=3,monetary_limits_disabled=False,max_steps=20,max_requests=80,max_seconds=900,
        role_reasoning_effort='low',solver_reasoning_effort='low',output_recovery_reasoning_effort='low',
        transport_recoveries=0,collaboration_evolution=baseline,collaboration_source_sha256=lock['sha256'],
        collaboration_learning={'enabled':False},gui_sync={'enabled':False},
        transport_gate_directory=str(R/'control/transport'),controller_gate_directory=str(R/'control/controller'),
        provider_hold_file=str(R/'provider-hold.json'),
        shared_budget={'path':str(R/'budget.sqlite'),'bucket':'miniwob','total_limit_cny':20,'bucket_limit_cny':20})
    jobs=[]
    for seed in [20261105,20261106]:
        for name,domain in [('form-sequence-3','form'),('search-engine','search'),('email-inbox-forward','navigation'),('navigate-tree','navigation')]:
            job={'id':f'miniwob-{name}-{seed}','name':name,'seed':seed,'domain':domain,'split':'train'};jobs.append(job)
            save(R/(job['id']+'.json'),job);save(R/(job['id']+'-config.json'),dict(cfg,task_id=job['id']))
    save(R/'manifest.json',{'tasks':jobs,'evolution_plan':{'min_distinct_training_tasks':8,'min_domains':3}})
    state={'status':'running','workers':4,'budget_cny':20,'runtime_sha256':lock['sha256'],'started':time.time(),'results':[]};save(statefile,state)
    stop=threading.Event()
    def execute(job):
        if stop.is_set() or (R/'USER-STOP.json').exists():return {'task_id':job['id'],'skipped':True}
        with (R/(job['id']+'.log')).open('w') as log:
            p=subprocess.run([sys.executable,str(Path(__file__).resolve()),'worker',str(R/(job['id']+'-config.json')),str(R/(job['id']+'.json')),str(R/job['id'])],stdout=log,stderr=subprocess.STDOUT)
        resultfile=R/job['id']/'result.json'
        result=json.loads(resultfile.read_bytes()) if resultfile.exists() else {'task_id':job['id'],'error':'worker failed; see log'}
        result['exit_code']=p.returncode
        if p.returncode or result.get('error'):stop.set()
        return result
    try:
        with concurrent.futures.ThreadPoolExecutor(max_workers=4) as pool:
            for future in concurrent.futures.as_completed([pool.submit(execute,j) for j in jobs]):
                state['results'].append(future.result());save(statefile,state)
        state['status']='episodes_completed'
        if len(state['results'])==8 and not any(r.get('error') or r.get('skipped') for r in state['results']) and not (R/'USER-STOP.json').exists():
            sys.path[:0]=[str(R/'deps'),str(R/'runtime/yz_source')]
            from python.batch_learning import learn_batch
            from python.runtime import MeteredClient
            learningcfg=dict(cfg,batch_registry=str(R/'registry'),task_id='miniwob-batch-learning',budget_cny=2,max_requests=2,max_seconds=300)
            state['status']='batch_learning';save(statefile,state)
            state['learning']=learn_batch(learningcfg,json.loads((R/'manifest.json').read_bytes()),[R/j['id']/'batch-source.json' for j in jobs],R/'learning',MeteredClient(learningcfg,R/'learning-meter'),NODE)
        state['status']='completed'
    except Exception as e:state.update(status='stopped',error=str(e));raise
    finally:state['finished']=time.time();save(statefile,state)
if __name__=='__main__':
    if len(sys.argv)>1 and sys.argv[1]=='worker':worker(*sys.argv[2:])
    else:main()
