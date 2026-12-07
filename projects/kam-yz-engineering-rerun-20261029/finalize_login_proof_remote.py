from pathlib import Path
import hashlib,json,os,signal,sys,time
import docker,psutil
P=Path('/data/share/lizh639');N=P/'kam-yz-engineering-rerun-20261029';C=P/'kam-yz-login-repair-20261030'
out=N/'history/login-probe-147-live-fixed'
receipt=json.loads((out/'receipt.json').read_text());auth=json.loads((out/'shopping-login.json').read_text())
assert receipt['passed'] and receipt['model_calls']==0 and auth['authenticated'] and auth['passed']
files=[C/'environments/webarena_verified/harness/web_worker.py',C/'environments/webarena_verified/harness/shopping_login.py',C/'SUZ/integrations/webarena_verified/shopping_login.py']
hashes={str(p.relative_to(C)):hashlib.sha256(p.read_bytes()).hexdigest() for p in files}
assert len({hashes[str(p.relative_to(C))] for p in files[1:]})==1
proof={'passed':True,'authenticated':True,'model_calls':0,'time':time.time(),'receipt':str(out/'receipt.json'),'auth_receipt':auth,'verified_files':hashes}
(C/'history/shopping-login-validation.json').write_text(json.dumps(proof,indent=2))
# The earlier cold-site diagnostic is redundant after the actual fixed browser
# passed. Release only this zero-inference probe's resources and startup lock.
stopped=[]
target=str(N/'probe_login_remote.py')
for p in psutil.process_iter(['pid','cmdline','uids']):
    if target in (p.info['cmdline'] or []):
        assert p.info['uids'].real==os.getuid();p.terminate();stopped.append(p.pid)
client=docker.from_env(timeout=1800)
for name in ['yz-login-probe-147-20261030','yz-login-probe-site-147-20261030']:
    try:container=client.containers.get(name)
    except docker.errors.NotFound:continue
    assert container.labels.get('owner')=='lizh639' and container.labels.get('purpose')=='zero-inference-login-probe'
    container.reload();(N/'history'/('archived-'+name+'.json')).write_text(json.dumps(container.attrs))
    if container.status=='running':container.stop(timeout=30)
    container.remove(v=False)
proof['cancelled_redundant_probe_pids']=stopped
(C/'history/shopping-login-validation.json').write_text(json.dumps(proof,indent=2));print(json.dumps(proof))
