"""Verify copied frozen assets and relocate infrastructure, never method code/tests."""
from pathlib import Path
import hashlib,json,os,socket,subprocess,sys,tarfile,time
R=Path(__file__).resolve().parent
assert socket.gethostname()=='l20-G8600-V7'
assert not (R/'MIGRATION-VERIFIED.json').exists()
def sha(p):
    with p.open('rb') as f:return hashlib.file_digest(f,'sha256').hexdigest()
original=json.loads((R/'ready.json').read_text())
(R/'historical-ready.json').write_bytes((R/'ready.json').read_bytes())
assert sha(R/'runtime.tar.gz')=='5bf5e07b11484acf7eaec34fb561104cf946c7fad680e98cb266cf2f933a9540'
with tarfile.open(R/'runtime.tar.gz') as archive:
    for name,digest in original['source_sha256'].items():
        assert hashlib.sha256(archive.extractfile('thld/src/'+name).read()).hexdigest()==digest,name
docker_root=subprocess.check_output(['docker','info','--format','{{.DockerRootDir}}'],text=True).strip()
net=json.loads(subprocess.check_output(['docker','network','inspect','bridge']))[0]
gateway=net['IPAM']['Config'][0]['Gateway'];assert gateway=='172.17.0.1'
changes=[]
def edit(p,old,new):
    before=p.read_text();assert old in before,str(p)
    (p.with_name(p.name+'.original')).write_bytes(p.read_bytes())
    p.write_text(before.replace(old,new));changes.append(dict(path=str(p.relative_to(R)),before=hashlib.sha256(before.encode()).hexdigest(),after=sha(p)))
for b in original['batches']:
    old=b['base'];base=R/'benchmarks'/Path(old).name
    assert sha(base/'protocol.json')==b['protocol_sha256']
    assert sha(base/'budget-profile.json')==b['budget_sha256']
    edit(base/'dependencies/network_proxy.py',"HOST,PORT='10.123.0.1',28479",f"HOST,PORT='{gateway}',28479")
    edit(base/'image_readiness.py','shutil.disk_usage("/var/lib/docker")',f'shutil.disk_usage({docker_root!r})')
    b['historical_base']=old;b['base']=str(base)
for s in original['tasks']:
    base=R/'benchmarks'/Path(s['base']).name;s['historical_base']=s['base'];s['base']=str(base)
    s['image_check']=str(R/'image-checks'/ (s['task']+'.json'))
    assert Path(s['image_check']).is_file()
    for name,digest in s['task_pins'].items():assert sha(base/'dependencies/official/tasks'/s['task']/name)==digest,(s['task'],name)
edit(R/'worker.py',"PY=Path('/mnt/sdb/home/lizh639/tb2-hld-v9-failed8-20261022/venv/bin/python')","PY=R/'venv/bin/python'")
wrapper='#!/bin/sh\nexec '+str(R/'tools/skopeo-libs/ld-linux-x86-64.so.2')+' --library-path '+str(R/'tools/skopeo-libs')+' '+str(R/'tools/skopeo.real')+' --policy '+str(R/'tools/policy.json')+' "$@"\n'
(R/'tools/skopeo').write_text(wrapper);(R/'tools/skopeo').chmod(0o700)
subprocess.run([str(R/'tools/skopeo'),'--version'],check=True)
python=next((R/'python').glob('cpython-3.12*/bin/python3.12'))
subprocess.run([str(python),'-m','venv','--without-pip',str(R/'venv')],check=True)
site=R/'venv/lib/python3.12/site-packages'
assert not list(site.iterdir());site.rmdir();site.symlink_to(R/'site-packages',target_is_directory=True)
subprocess.run([str(R/'venv/bin/python'),'-c','import harbor,importlib.metadata as m;from harbor.trial.trial import Trial;assert m.version("harbor")=="0.24.0";print("Harbor 0.24.0 import verified")'],check=True)
for name in ['state','logs']:(R/name).mkdir(exist_ok=True)
original.update(deployment_host=socket.gethostname(),migration_source='BC-Server01 read-only export',fresh_tasks=89,reused_results=0)
(R/'ready.json').write_text(json.dumps(original,indent=2))
print('assets_ready_for_preflight',flush=True)
deadline=time.monotonic()+3600
for s in original['tasks']:
    while True:
        try:done=json.loads((R/'CACHE-TRANSFER.json').read_text())['tasks']
        except (FileNotFoundError,json.JSONDecodeError):done=[]
        if s['task'] in done:break
        assert time.monotonic()<deadline,'Dependency transfer deadline exceeded'
        time.sleep(3)
    base=Path(s['base']);folder=base/'dependency-cache'/s['task'];ready=json.loads((folder/'ready.json').read_text())
    assert sha(folder/'dependencies.tar')==ready['archive_sha256'],s['task']
    assert sha(base/'dependencies/official/tasks'/s['task']/'tests/test.sh')==ready['test_sha256']
print('all_89_dependency_archives_verified',flush=True)
files=['coordinator.py','worker.py','agents.py','entry_harbor.py','environment_start.py','storage_guard.py','runtime.tar.gz','ready.json']
proof=dict(host=socket.gethostname(),tasks=89,method_unchanged=True,tests_unchanged=True,harbor='0.24.0',docker_root=docker_root,bridge_gateway=gateway,infrastructure_changes=changes,deployment_sha256={n:sha(R/n) for n in files})
(R/'MIGRATION-VERIFIED.json').write_text(json.dumps(proof,indent=2))
print(json.dumps(proof),flush=True)
