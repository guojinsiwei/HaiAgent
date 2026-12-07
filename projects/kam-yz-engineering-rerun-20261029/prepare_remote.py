from pathlib import Path
import ast,hashlib,json,shutil,tarfile,time
P=Path('/data/share/lizh639');OLD=P/'kam-stability-rollout-20261029';N=P/'kam-yz-engineering-rerun-20261029';S=N/'SUZ'
def read(p):return json.loads(p.read_text())
def save(p,v):p.parent.mkdir(parents=True,exist_ok=True);p.write_text(json.dumps(v,indent=2))
archive=Path('/tmp/kam-yz-engineering-source.tar.gz')
assert hashlib.sha256(archive.read_bytes()).hexdigest()=='d49dd7d90ceef886b9f46c26099782f2600ea75a97794553280c68ab3315cbbc'
assert not S.exists(),'Prepared candidate exists; inspect instead of overwrite'
S.mkdir(parents=True)
with tarfile.open(archive) as t:t.extractall(S,filter='data')
for name in ['logs','gates','preflight-logs','history','control']:(N/name).mkdir(exist_ok=True)
(N/'accounting').symlink_to((OLD/'accounting').resolve(),target_is_directory=True)
for name in ['admission','environment-start']:(N/'control'/name).symlink_to(OLD/'control'/name,target_is_directory=True)
shutil.copy2(OLD/'control/concurrency.json',N/'control/concurrency.json')
for name in ['jobs.json','evaluation-cohort-v2.json','webarena-verified-full.json','run_job.py','release_gate.py','record_archive.py','preflight_web_grader.py','runtime_preflight.py']:
    shutil.copy2(OLD/name,N/name)
# Preserve server-specific login setup locally on the server; no credentials are exported.
prior=(OLD/'environments/webarena_verified/harness/web_worker.py').read_text()
node=next(n for n in ast.parse(prior).body if isinstance(n,ast.ClassDef) and n.name=='VerifiedBrowser')
login=''.join(prior.splitlines(keepends=True)[node.lineno-1:node.end_lineno])
worker=(S/'integrations/webarena_verified/web_worker.py').read_text()
node=next(n for n in ast.parse(worker).body if isinstance(n,ast.ClassDef) and n.name=='VerifiedBrowser')
lines=worker.splitlines(keepends=True);worker=''.join(lines[:node.lineno-1])+login+''.join(lines[node.end_lineno:])
worker=worker.replace("cfg.update(transport_gate_directory='/transport-gate',", "cfg.update(transport_gate_directory='/transport-gate/model',controller_gate_directory='/transport-gate/controller',")
compile(worker,'web_worker.py','exec');(S/'integrations/webarena_verified/web_worker.py').write_text(worker)
for b in ['osworld','webarena_verified']:
    src=OLD/'environments'/b;dst=N/'environments'/b;dst.mkdir(parents=True)
    for p in src.iterdir():
        if p.name in ['runs','preflights','preflight','SUZ','__pycache__','runtime-ready.json','grader-ready.json','source-lock.json']:continue
        target=dst/p.name
        if p.is_symlink():target.symlink_to(p.resolve(),target_is_directory=p.is_dir())
        elif p.is_dir() and p.name not in ['tasks','harness']:target.symlink_to(p.resolve(),target_is_directory=True)
        elif p.is_dir():shutil.copytree(p,target,ignore=shutil.ignore_patterns('__pycache__','*.pyc'))
        else:shutil.copy2(p,target)
    (dst/'SUZ').symlink_to(S,target_is_directory=True)
    for p in dst.rglob('*.py'):
        if p.is_symlink() or any(parent.is_symlink() for parent in p.parents if parent!=dst):continue
        p.write_text(p.read_text().replace(OLD.name,N.name))
    shutil.copy2(S/'integrations/runtime_guard.py',dst/'runtime_guard.py')
    if b=='osworld':
        p=dst/'environment.py';p.write_text(p.read_text().replace('self.client.api.timeout=600','self.client.api.timeout=1800'))
    else:
        (dst/'harness/web_worker.py').write_text(worker)
        p=dst/'launch.py';p.write_text(p.read_text().replace('docker.from_env(timeout=600)','docker.from_env(timeout=1800)'))
    cfg=read(dst/'model-config.json')
    cfg['transport_gate_directory']=str(N/'control/admission/model')
    cfg['controller_gate_directory']=str(N/'control/admission/controller')
    save(dst/'model-config.json',cfg)
save(N/'experiment.json',{'authorized':True,'method':'YZ engineering repair','created':time.time(),
    'total_budget_cny':800,'per_task_cny':8,'all_historical_charges_retained':True,'cpu_only':True,'max_active':30})
save(N/'run-display-name.json',{'display_name':'YZ engineering repair','parent':'YZ','parent_root':str(OLD)})
save(N/'prepared.json',{'prepared':True,'paid_calls_started':False,'parent':str(OLD),'original_results_preserved':True})
print(json.dumps(read(N/'prepared.json')))
