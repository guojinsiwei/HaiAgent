"""Two isolated CPU browser trials; wait only for the sites each task requires."""
import concurrent.futures,fcntl,hashlib,json,shlex,subprocess,sys,threading,time,uuid
from pathlib import Path
import docker,requests
from webarena_verified import WebArenaVerified
from webarena_verified.types.config import WebArenaVerifiedConfig
ROOT=Path(__file__).resolve().parent;CAMPAIGN=ROOT.parents[1]
sys.path.append('/data/share/lizh639/opencua-baseline-516-20261026');sys.path.insert(0,str(CAMPAIGN));sys.path.insert(0,str(ROOT/'harness'))
from record_archive import archive_trial
from cpu_contract import validate_cpu_host
from repair1.grading_compat import install as install_grading_compat
install_grading_compat()
sys.path.insert(0,str(ROOT))
from runtime_guard import install_docker_reads,startup_slot,create_named,run_named,start_known,wait_exit,cleanup,create_network_named
install_docker_reads()
CLIENT=docker.from_env(timeout=600)
LABELS={'owner':'lizh639','experiment':'suz-planner-evidence100-20261028'}
SECRET=Path('/data/share/lizh639/suz-osworld30-20261024/secrets/api-key')
IMAGE='suz-web-ocr-cpu:20261028'
MAP_LOCK=threading.Lock()
def write(p,x):
    temp=p.with_suffix('.tmp');temp.write_text(json.dumps(x,indent=2));temp.replace(p)
def ready(site):
    p=ROOT/'sites'/(site+'.json')
    return json.loads(p.read_text()) if p.exists() else {'stage':'not_started'}
def cpu(c):c.reload();validate_cpu_host(c.attrs['HostConfig'])
def trial(path,preflight=False):
    task=json.loads(path.read_text());taskid=task['task_id'];out=ROOT/('preflights' if preflight else 'runs/suz')/str(taskid)
    if out.exists():return dict(task=taskid,status='preserved')
    out.mkdir(parents=True)
    name='suz-sem50-web-'+uuid.uuid4().hex[:10]
    network=None;sites=[];worker=None;record=dict(task=taskid,sites=task['sites'],started=time.time(),stage='setup')
    locked='map' in task['sites']
    if locked:MAP_LOCK.acquire()
    startup=startup_slot('webarena-start');startup.__enter__();startup_held=True
    try:
        record.update(trial_name=name,setup_phase='creating_network');write(out/'deployment.json',record)
        network=create_network_named(CLIENT,name,labels=dict(LABELS,task=str(taskid)))
        record.update(network_id=network.id,setup_phase='creating_site');write(out/'deployment.json',record)
        urls={};configs={}
        for site in task['sites']:
            provision=ready(site);assert provision['stage']=='ready'
            port=provision['container_port'];ctrl=provision['control_port'];alias=site.replace('_','-')
            url='http://'+alias+(':'+str(port) if port!=80 else '');urls[site]=url
            container=create_named(CLIENT,provision['image_id'],name=name+'-'+alias,detach=True,runtime='runc',labels=LABELS,
                mem_limit='12g' if site in {'gitlab','map'} else '8g',nano_cpus=4_000_000_000,
                environment={'WA_ENV_CTRL_EXTERNAL_SITE_URL':url,'CUDA_VISIBLE_DEVICES':'','NVIDIA_VISIBLE_DEVICES':'void'},
                volumes=provision.get('volumes',{}),ports={str(port)+'/tcp':('127.0.0.1',None),str(ctrl)+'/tcp':('127.0.0.1',None)})
            sites.append(container);record.update(site_container_ids=[c.id for c in sites]);write(out/'deployment.json',record);network.connect(container,aliases=[alias]);start_known(container);cpu(container)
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
                from http_readiness import wait_reddit_login
                login_receipt=wait_reddit_login(ports[str(port)+'/tcp'][0]['HostPort'],alias,timeout=600)
                write(out/'reddit-http-readiness.json',login_receipt)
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
        # Warm each real start route before Chromium; login readiness alone
        # does not prove the Magento homepage is compiled and responsive.
        from urllib.parse import urlsplit
        navigation=[]
        for target in inputs['start_urls']:
            parsed=urlsplit(target)
            selected=next((s for s in sites if s.name.endswith('-'+parsed.hostname)),None)
            if selected is None:continue
            selected.reload()
            site_name=next(k for k,v in urls.items() if urlsplit(v).hostname==parsed.hostname)
            site_port=ready(site_name)['container_port']
            local_port=selected.attrs['NetworkSettings']['Ports'][str(site_port)+'/tcp'][0]['HostPort']
            path=parsed.path or '/'
            if parsed.query:path+='?'+parsed.query
            deadline=time.monotonic()+600;stable=0
            while time.monotonic()<deadline:
                try:
                    response=requests.get('http://127.0.0.1:'+local_port+path,headers={'Host':parsed.netloc},timeout=60,allow_redirects=False)
                    stable=stable+1 if response.status_code<500 else 0
                    navigation.append(dict(status=response.status_code,bytes=len(response.content),stable=stable))
                    if stable>=3:break
                except requests.RequestException as exc:
                    stable=0;navigation.append(dict(error=type(exc).__name__))
                time.sleep(2)
            if stable<3:raise RuntimeError('Actual start URL failed read-only readiness')
        write(out/'start-url-readiness.json',navigation)
        config={'test_data_file':str(CAMPAIGN/'webarena-verified-full.json'),'environments':configs}
        write(out/'grader-config.json',config)
        volumes={str(ROOT):{'bind':'/campaign','mode':'ro'},str(out):{'bind':'/output','mode':'rw'},
            str(ROOT/'harness'):{'bind':'/opt/harness','mode':'ro'},str(SECRET):{'bind':'/secret/api-key','mode':'ro'},
            str(CAMPAIGN/'accounting'):{'bind':'/accounting','mode':'rw'},str(CAMPAIGN/'control'):{'bind':'/control','mode':'rw'},str(Path('/data/share/lizh639/transport-gate-r18-20261028')):{'bind':'/transport-gate','mode':'rw'},str(Path('/data/share/lizh639/suz-two-bench-unbounded-20261027/control')):{'bind':'/provider-control','mode':'rw'},str(SECRET.parent.resolve()):{'bind':'/provider-secret','mode':'ro'}}
        worker=run_named(CLIENT,IMAGE,name=name+'-worker',command=['python','-u','/opt/harness/web_worker.py']+(['--preflight'] if preflight else []),detach=True,runtime='runc',
            network=network.name,volumes=volumes,mounts=[docker.types.Mount('/campaign/SUZ',str(CAMPAIGN/'SUZ'),type='bind',read_only=True),docker.types.Mount('/opt/SUZ',str(CAMPAIGN/'SUZ'),type='bind',read_only=True)],labels=LABELS,mem_limit='8g',nano_cpus=4_000_000_000,shm_size='1g',tmpfs={'/tmp':'rw,nosuid,size=1g,mode=1777'},
            environment={'CUDA_VISIBLE_DEVICES':'','NVIDIA_VISIBLE_DEVICES':'void'})
        cpu(worker);record.update(stage='running',worker=worker.name,worker_image=worker.image.id,site_containers=[dict(name=c.name,image=c.image.id) for c in sites])
        write(out/'deployment.json',record)
        startup.__exit__(None,None,None);startup_held=False
        code=wait_exit(worker,2**53-1)['StatusCode'];(out/'container.log').write_bytes(worker.logs())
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
                if not network.attrs.get('Containers'):network.remove()
            except Exception as exc:record['cleanup_error']=str(exc)[:300]
        record['finished']=time.time();write(out/'deployment.json',record)
        archive_trial(out)
        if locked:MAP_LOCK.release()
    return record
if __name__=='__main__':
    import argparse
    p=argparse.ArgumentParser();p.add_argument('--task',required=True);p.add_argument('--preflight',action='store_true');a=p.parse_args()
    task=(ROOT/a.task).resolve()
    allowed={(ROOT/r['path']).resolve() for r in json.loads((ROOT/'task-manifest.json').read_text())['tasks']}
    assert task in allowed
    result=trial(task,a.preflight);print(json.dumps(result),flush=True)
    if result.get('stage')!=('preflight_passed' if a.preflight else 'completed'):raise SystemExit(1)
