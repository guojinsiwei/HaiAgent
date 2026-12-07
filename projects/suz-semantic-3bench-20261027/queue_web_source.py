"""Two isolated CPU browser trials; wait only for the sites each task requires."""
import concurrent.futures,fcntl,hashlib,json,shlex,subprocess,sys,threading,time,uuid
from pathlib import Path
import docker,requests
from webarena_verified import WebArenaVerified
from webarena_verified.types.config import WebArenaVerifiedConfig
ROOT=Path(__file__).resolve().parent/'webarena_verified-repair2';CAMPAIGN=ROOT.parent
sys.path.insert(0,str(CAMPAIGN));sys.path.insert(0,str(ROOT/'harness'))
from record_archive import archive_trial
from cpu_contract import validate_cpu_host
from repair1.grading_compat import install as install_grading_compat
install_grading_compat()
sys.path.insert(0,str(ROOT))
from runtime_guard import install_docker_reads,startup_slot,create_named,run_named,start_known,wait_exit,cleanup
install_docker_reads()
CLIENT=docker.from_env(timeout=300)
LABELS={'owner':'lizh639','experiment':'opencua-baseline-516-20261026'}
SECRET=Path('/data/share/lizh639/suz-osworld30-20261024/secrets/api-key')
IMAGE='suz-web-runtime-fixed:20261026'
MAP_LOCK=threading.Lock()
def write(p,x):
    temp=p.with_suffix('.tmp');temp.write_text(json.dumps(x,indent=2));temp.replace(p)
def ready(site):
    p=ROOT/'sites'/(site+'.json')
    return json.loads(p.read_text()) if p.exists() else {'stage':'not_started'}
def cpu(c):c.reload();validate_cpu_host(c.attrs['HostConfig'])
def trial(path,preflight=False):
    task=json.loads(path.read_text());taskid=task['task_id'];out=ROOT/('preflights' if preflight else 'runs/opencua_baseline')/str(taskid)
    if out.exists():return dict(task=taskid,status='preserved')
    out.mkdir(parents=True)
    name='opencua516-web-'+uuid.uuid4().hex[:10]
    network=None;sites=[];worker=None;record=dict(task=taskid,sites=task['sites'],started=time.time(),stage='setup')
    locked='map' in task['sites']
    if locked:MAP_LOCK.acquire()
    startup=startup_slot('webarena-start');startup.__enter__();startup_held=True
    try:
        network=CLIENT.networks.create(name,labels=LABELS)
        urls={};configs={}
        for site in task['sites']:
            provision=ready(site);assert provision['stage']=='ready'
            port=provision['container_port'];ctrl=provision['control_port'];alias=site.replace('_','-')
            url='http://'+alias+(':'+str(port) if port!=80 else '');urls[site]=url
            container=create_named(CLIENT,provision['image_id'],name=name+'-'+alias,detach=True,runtime='runc',labels=LABELS,
                mem_limit='12g' if site in {'gitlab','map'} else '8g',nano_cpus=4_000_000_000,
                environment={'WA_ENV_CTRL_EXTERNAL_SITE_URL':url,'CUDA_VISIBLE_DEVICES':'','NVIDIA_VISIBLE_DEVICES':'void'},
                volumes=provision.get('volumes',{}),ports={str(port)+'/tcp':('127.0.0.1',None),str(ctrl)+'/tcp':('127.0.0.1',None)})
            sites.append(container);network.connect(container,aliases=[alias]);start_known(container);cpu(container)
            container.reload();ports=container.attrs['NetworkSettings']['Ports']
            control='http://127.0.0.1:'+ports[str(ctrl)+'/tcp'][0]['HostPort']
            for _ in range(180):
                try:
                    r=requests.get(control+'/status',timeout=8)
                    if r.ok and r.json().get('success'):break
                except (requests.RequestException,ValueError):pass
                container.reload()
                if container.status!='running':raise RuntimeError(site+' exited during initialization')
                time.sleep(5)
            else:raise RuntimeError(site+' service readiness timeout')
            # Official CLI handles base_url consistently across image revisions.
            init=container.exec_run(['/usr/local/bin/env-ctrl','--verbose','init','--base-url',url],demux=True)
            (out/(site+'-init.stdout')).write_bytes(init.output[0] or b'')
            (out/(site+'-init.stderr')).write_bytes(init.output[1] or b'')
            if init.exit_code!=0:raise RuntimeError(site+' official init failed')
            # env-ctrl readiness precedes first-request Magento cache compilation.
            # Exercise the real login page without a model before opening Chromium.
            if site in {'shopping','shopping_admin'}:
                webport=ports[str(port)+'/tcp'][0]['HostPort']
                public_path='/customer/account/login/' if site=='shopping' else '/admin/'
                warm=[];deadline=time.monotonic()+900
                while time.monotonic()<deadline:
                    t=time.monotonic()
                    try:
                        response=requests.get('http://127.0.0.1:'+webport+public_path,headers={'Host':alias},timeout=45,allow_redirects=False)
                        warm.append(dict(code=response.status_code,seconds=time.monotonic()-t,bytes=len(response.content)))
                        if response.status_code<500:break
                    except requests.RequestException as exc:warm.append(dict(error=type(exc).__name__,seconds=time.monotonic()-t))
                    time.sleep(5)
                write(out/(site+'-http-readiness.json'),warm)
                if not warm or warm[-1].get('code',599)>=500:raise RuntimeError(site+' real HTTP readiness failed before model calls')
            if site=='reddit':
                sql='CREATE INDEX IF NOT EXISTS suz_comments_submission_parent_visibility_time ON public.comments (submission_id,parent_id,visibility,timestamp); ANALYZE public.comments;'
                tuning=container.exec_run(['su','postgres','-c','psql -v ON_ERROR_STOP=1 -d postmill -c '+shlex.quote(sql)])
                assert tuning.exit_code==0,'Reddit index initialization failed'
            configs['__'+site.upper()+'__']={'urls':[url],'active_url_idx':0}
        # Only public task instructions and start URLs are exposed to the model worker.
        inputs={key:task[key] for key in ['task_id','sites','intent','start_urls']}
        inputs['site_urls']=urls
        for key,value in urls.items():
            inputs['start_urls']=[u.replace('__'+key.upper()+'__',value) for u in inputs['start_urls']]
        write(out/'agent-input.json',inputs)
        config={'test_data_file':str(CAMPAIGN/'webarena-verified-full.json'),'environments':configs}
        write(out/'grader-config.json',config)
        volumes={str(ROOT):{'bind':'/campaign','mode':'ro'},str(out):{'bind':'/output','mode':'rw'},
            str(ROOT/'harness'):{'bind':'/opt/harness','mode':'ro'},str(SECRET):{'bind':'/secret/api-key','mode':'ro'},
            str(CAMPAIGN/'accounting'):{'bind':'/accounting','mode':'rw'}}
        worker=run_named(CLIENT,IMAGE,name=name+'-worker',command=['python','-u','/opt/harness/web_worker.py']+(['--preflight'] if preflight else []),detach=True,runtime='runc',
            network=network.name,volumes=volumes,labels=LABELS,mem_limit='8g',nano_cpus=4_000_000_000,shm_size='1g',
            environment={'CUDA_VISIBLE_DEVICES':'','NVIDIA_VISIBLE_DEVICES':'void'})
        cpu(worker);record.update(stage='running',worker=worker.name,worker_image=worker.image.id,site_containers=[dict(name=c.name,image=c.image.id) for c in sites])
        write(out/'deployment.json',record)
        startup.__exit__(None,None,None);startup_held=False
        code=wait_exit(worker,9000)['StatusCode'];(out/'container.log').write_bytes(worker.logs())
        state=json.loads((out/'worker-status.json').read_text())
        if preflight:
            assert code==0 and state['stage']=='preflight_passed',state
            record.update(stage='preflight_passed',model_calls=0)
            return record
        assert code==0 and state['stage']=='ready_for_official_grading',state
        execution=json.loads((out/'execution.json').read_text())
        evaluator=WebArenaVerified(config=WebArenaVerifiedConfig.model_validate(config))
        graded=evaluator.evaluate_task(task_id=taskid,agent_response=out/'agent_response.json',network_trace=out/'network.har')
        write(out/'official-eval.json',graded.model_dump(mode='json'))
        if str(graded.status).lower()=='error':raise RuntimeError('Official grading error; recover from saved HAR/response')
        result={**execution,'official_score':graded.score,'official_status':str(graded.status),'grading_error':None}
        write(out/'result.json',result);record.update(stage='completed',official_score=graded.score)
    except Exception as exc:
        record.update(stage='engineering_failure',error=type(exc).__name__+': '+str(exc)[:900])
    finally:
        if startup_held:startup.__exit__(None,None,None)
        cleanup(worker,out)
        for c in sites:cleanup(c,None)
        if network:
            try:
                network.reload();write(out/'network-inspect.json',network.attrs)
            except Exception as exc:record['cleanup_error']=str(exc)[:300]
        record['finished']=time.time();write(out/'deployment.json',record)
        archive_trial(out)
        if locked:MAP_LOCK.release()
    return record
def main():
    lock=(ROOT/'queue.lock').open('w');fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
    assert json.loads((ROOT/'grader-ready.json').read_text())['passed']
    pending=list(sorted((ROOT/'tasks').glob('webarena-*.json')));assert len(pending)==200
    deadline=time.monotonic()+86400;failures=[]
    with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
        active={}
        while active or pending:
            if not (ROOT/'STOP_DISPATCH').exists():
                for path in list(pending):
                    if len(active)>=2:break
                    sites=json.loads(path.read_text())['sites']
                    if all(ready(s)['stage']=='ready' for s in sites):
                        active[pool.submit(trial,path)]=path;pending.remove(path)
            if active:
                done,_=concurrent.futures.wait(active,timeout=30,return_when=concurrent.futures.FIRST_COMPLETED)
                for f in done:
                    row=f.result();del active[f]
                    if row.get('stage')=='engineering_failure':failures.append(row)
                    with (ROOT/'queue-events.jsonl').open('a') as log:log.write(json.dumps(row)+'\n')
            elif pending:
                if time.monotonic()>deadline or all(any(ready(s)['stage']=='engineering_failure' for s in json.loads(p.read_text())['sites']) for p in pending):break
                time.sleep(15)
            write(ROOT/'queue-status.json',dict(updated=time.time(),active=len(active),pending=[p.stem for p in pending],engineering=len(failures)))
            if (ROOT/'STOP_DISPATCH').exists() and not active:break
    write(ROOT/'queue-final.json',dict(updated=time.time(),pending=[p.stem for p in pending],engineering=failures))
if __name__=='__main__':main()
