"""Restore exact pinned images through an alternate transport; no model calls."""
from pathlib import Path
import hashlib,json,subprocess,time,tomllib
R=Path(__file__).resolve().parent
READY=json.loads((R/'ready.json').read_text())
SKOPEO=str(R/'tools/skopeo')
def write(path,value):
    temporary=path.with_suffix(path.suffix+'.tmp')
    temporary.write_text(json.dumps(value,indent=2));temporary.replace(path)
def fingerprint(image):
    doc=json.loads(subprocess.check_output(['docker','image','inspect',image],text=True))[0];cfg=doc['Config']
    content=dict(rootfs=doc['RootFS'],arch=doc['Architecture'],os=doc['Os'],config={k:cfg.get(k) for k in ('Cmd','Entrypoint','Env','WorkingDir','User','Volumes','ExposedPorts','Healthcheck')})
    if content['config']['User']=='':content['config']['User']=None
    return hashlib.sha256(json.dumps(content,sort_keys=True).encode()).hexdigest(),doc['Id']
rows=[]
for state_path in (R/'state').glob('*.json'):
    state=json.loads(state_path.read_text());error=state.get('engineering_failure','')
    if 'skopeo' not in error and 'Image manifest download failed' not in error:continue
    task=state['task'];assert not list((R/'jobs'/('thld-'+task)).rglob('requests.jsonl'))
    assert not (R/'jobs'/('thld-'+task)).exists(),task
    spec=next(s for s in READY['tasks'] if s['task']==task);base=Path(spec['base'])
    image=tomllib.loads((base/'dependencies/official/tasks'/task/'task.toml').read_text())['environment']['docker_image']
    cache=base/'image-cache'/task;cache.mkdir(parents=True,exist_ok=True);source_file=cache/'source.json'
    pin=json.loads(source_file.read_text()) if source_file.exists() else None
    if pin: digest=pin['digest'];ref='docker://docker.1ms.run/'+image.rsplit(':',1)[0]+'@'+digest
    else:
        ref='docker://docker.1ms.run/'+image
        raw=subprocess.run([SKOPEO,'inspect','--raw',ref],capture_output=True,timeout=90,check=True).stdout
        digest='sha256:'+hashlib.sha256(raw).hexdigest()
        pin=dict(task=task,image=image,digest=digest,source=ref,transport_recovery=True,time=time.time())
        write(source_file,pin);ref='docker://docker.1ms.run/'+image.rsplit(':',1)[0]+'@'+digest
    expected=json.loads(Path(spec['image_check']).read_text())['signature']['images']['main']
    try:actual,image_id=fingerprint(image)
    except subprocess.CalledProcessError:actual=image_id=None
    if [actual]!=expected:
        raw=subprocess.run([SKOPEO,'inspect','--raw',ref],capture_output=True,timeout=90,check=True).stdout
        assert 'sha256:'+hashlib.sha256(raw).hexdigest()==digest,task
        log=R/'image-repair-download.log'
        with log.open('ab',buffering=0) as stream:
            subprocess.run([SKOPEO,'copy','--retry-times','10','--override-os','linux','--override-arch','amd64',ref,'docker-daemon:'+image],stdout=stream,stderr=stream,timeout=3600,check=True)
        actual,image_id=fingerprint(image)
    assert expected==[actual],task
    row=dict(task=task,image=image,digest=digest,image_id=image_id,fingerprint=actual,transport='existing exact local image or docker.1ms.run',verified=True)
    rows.append(row);write(R/'IMAGE-REPAIR-PROGRESS.json',dict(time=time.time(),completed=len(rows),rows=rows))
write(R/'IMAGE-REPAIR-READY.json',dict(time=time.time(),completed=len(rows),tasks=[r['task'] for r in rows],rows=rows,paid_calls=0))
print(json.dumps(dict(completed=len(rows),tasks=[r['task'] for r in rows])))
