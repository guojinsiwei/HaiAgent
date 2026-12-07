"""Keep the original public-only verifier proxy inside each trial's network."""
import contextlib,json,os,subprocess,time,uuid
from pathlib import Path
ROOT=Path(__file__).resolve().parent
def call(args,timeout=30):return subprocess.check_output(['docker',*args],text=True,timeout=timeout).strip()
@contextlib.contextmanager
def verifier_network(verifier):
    from harbor.environments.docker.docker import _sanitize_docker_compose_project_name
    project=_sanitize_docker_compose_project_name(verifier.environment.session_id)
    ids=call(['ps','-aq','--filter','label=com.docker.compose.project='+project,'--filter','label=com.docker.compose.service=main']).split()
    assert len(ids)==1,'Verifier proxy requires exactly one owning main container'
    main=json.loads(call(['inspect',ids[0]]))[0]
    networks=list(main['NetworkSettings']['Networks'])
    network=next((n for n in networks if n.endswith('_default')),networks[0] if len(networks)==1 else None)
    assert network and network not in ('host','none'),'Cannot identify trial network'
    owner='thld-proxy-'+uuid.uuid4().hex
    script=Path(os.environ['THLD_BENCH_ROOT'])/'dependencies/network_proxy.py'
    command='import runpy; m=runpy.run_path("/proxy.py"); s=m["ThreadingHTTPServer"](("0.0.0.0",28479),m["Handler"]); print("PROXY_READY",flush=True); s.serve_forever()'
    cid=call(['run','-d','--name',owner,'--label','thld.proxy.owner='+owner,'--network',network,'--read-only','--cap-drop','ALL','--security-opt','no-new-privileges','--user','65534','--memory','512m','--cpus','0.5','--pids-limit','64','--mount','type=bind,src='+str(script)+',dst=/proxy.py,readonly','--entrypoint','python3','alexgshaw/headless-terminal:20251031','-c',command],timeout=90)
    old=dict(verifier.verifier_env or {});receipt=dict(owner=owner,container=cid,network=network,public_only_handler_unchanged=True)
    try:
        doc=json.loads(call(['inspect',cid]))[0]
        assert doc['Config']['Labels']['thld.proxy.owner']==owner
        ip=doc['NetworkSettings']['Networks'][network]['IPAddress'];assert ip
        for _ in range(40):
            if 'PROXY_READY' in call(['logs',cid]):break
            time.sleep(.25)
        else:raise RuntimeError('Verifier proxy did not become ready')
        proxy='http://'+ip+':28479'
        verifier.verifier_env=dict(old,HTTP_PROXY=proxy,HTTPS_PROXY=proxy,http_proxy=proxy,https_proxy=proxy,NO_PROXY='localhost,127.0.0.1,::1',no_proxy='localhost,127.0.0.1,::1')
        yield
    finally:
        verifier.verifier_env=old
        doc=json.loads(call(['inspect',cid]))[0]
        assert doc['Config']['Labels']['thld.proxy.owner']==owner
        receipt['final_state']=doc['State']
        receipt['log']=subprocess.run(['docker','logs',cid],capture_output=True,text=True,timeout=30).stderr[-2000:]
        call(['rm','-f',cid]);receipt['cleanup_verified']=True
        (verifier.trial_paths.verifier_dir/'proxy-migration.json').write_text(json.dumps(receipt,indent=2))
