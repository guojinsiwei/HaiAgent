# Appended to the already validated Harbor run adapter during deployment.
def save_state(task,**fields):
    p=R/'state'/f'{task}.json';tmp=p.with_suffix('.tmp');tmp.write_text(json.dumps(dict(task=task,time=time.time(),**fields),indent=2));tmp.replace(p)
def prepare(task,spec):
    import hashlib,tomllib
    sys.path.append(str(OLD))
    from image_readiness import ensure
    for name,digest in spec['task_pins'].items():
        assert hashlib.sha256((OLD/'dependencies/official/tasks'/task/name).read_bytes()).hexdigest()==digest
    try:ensure(task)
    except RuntimeError as e:
        if 'identity' not in str(e).lower():raise
    config=tomllib.loads((OLD/'dependencies/official/tasks'/task/'task.toml').read_text())
    image=config.get('environment',{}).get('docker_image')
    if image:
        doc=json.loads(subprocess.check_output(['docker','image','inspect',image]))[0];cfg=doc['Config']
        content=dict(rootfs=doc['RootFS'],arch=doc['Architecture'],os=doc['Os'],config={k:cfg.get(k) for k in ('Cmd','Entrypoint','Env','WorkingDir','User','Volumes','ExposedPorts','Healthcheck')})
        fingerprint=hashlib.sha256(json.dumps(content,sort_keys=True).encode()).hexdigest()
        expected=json.loads(Path(spec['image_check']).read_text())['signature']['images']['main']
        assert expected==[fingerprint], 'Task image filesystem/config differs from historical environment'
    save_state(task,phase='preflight')
    pre=run(task,True)
    proof=json.loads((Path(pre['trial'])/'effective-agent-timeout.json').read_text());assert proof['timeout_sec']==7500
    return pre
if __name__=='__main__':
    task=sys.argv[1];key=json.load(sys.stdin)['key']
    spec=next(x for x in json.loads((R/'ready.json').read_text())['tasks'] if x['task']==task)
    (R/'state'/f'{task}.started').open('x').write(str(time.time()))
    try:
        save_state(task,phase='preparing_environment')
        pre=prepare(task,spec)
        save_state(task,phase='solving',preflight=pre)
        os.environ['THLD_MODEL_KEY']=key
        result=run(task,False)
        save_state(task,phase='finished',**{k:v for k,v in result.items() if k!='task'})
    except Exception as error:
        save_state(task,phase='finished',engineering_failure=str(error).replace(key,'[redacted]'))
        raise
