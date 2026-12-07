from pathlib import Path
import copy,hashlib,json,subprocess
r=Path(__file__).resolve().parent;p=r/'worker.py'
before=p.read_text();needle="        fingerprint=hashlib.sha256(json.dumps(content,sort_keys=True).encode()).hexdigest()"
assert before.count(needle)==1 and 'Docker 29' not in before
replacement="        # Docker 29 omits the default empty User; Docker 28 reports it as ''.\n        if content['config']['User']=='':content['config']['User']=None\n"+needle
p.with_name('worker.py.before-docker-user').write_bytes(p.read_bytes());p.write_text(before.replace(needle,replacement))
doc=json.loads(subprocess.check_output(['docker','image','inspect','alexgshaw/headless-terminal:20251031']))[0]
c=dict(rootfs=doc['RootFS'],arch=doc['Architecture'],os=doc['Os'],config={k:doc['Config'].get(k) for k in ('Cmd','Entrypoint','Env','WorkingDir','User','Volumes','ExposedPorts','Healthcheck')})
expected=json.loads((r/'image-checks/headless-terminal.json').read_text())['signature']['images']['main'][0]
def sig(value):
    value=copy.deepcopy(value)
    if value['config']['User']=='':value['config']['User']=None
    return hashlib.sha256(json.dumps(value,sort_keys=True).encode()).hexdigest()
assert sig(c)==expected
missing=copy.deepcopy(c);missing['config']['User']=None;assert sig(missing)==expected
for k,v in [('User','1001'),('WorkingDir','/wrong'),('Cmd',['false']),('Env',[])]:
    changed=copy.deepcopy(c);changed['config'][k]=v;assert sig(changed)!=expected
changed=copy.deepcopy(c);changed['rootfs']['Layers'][0]='sha256:'+'0'*64;assert sig(changed)!=expected
proof=dict(scope='Only empty/default User normalization between Docker 28 and 29',historical_fingerprint=expected,checks=7,paid_calls=0,before_sha256=hashlib.sha256(before.encode()).hexdigest(),after_sha256=hashlib.sha256(p.read_bytes()).hexdigest())
(r/'DOCKER-USER-COMPAT.json').write_text(json.dumps(proof,indent=2));print(json.dumps(proof))
