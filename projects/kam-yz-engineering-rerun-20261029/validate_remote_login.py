from pathlib import Path
import hashlib,json,os,re,shutil,subprocess,time
N=Path('/data/share/lizh639/kam-yz-login-repair-20261030');S=N/'SUZ'
PY=N.parent/'suz-osworld20-20261023/.venv/bin/python';NODE=PY.parent/'node'
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def save(p,v):p.write_text(json.dumps(v,indent=2))
temporary=Path('/dev/shm/kam-login-validation-lizh639-20261030');temporary.mkdir(parents=True,exist_ok=True)
env=dict(os.environ,TMPDIR=str(temporary),TMP=str(temporary),TEMP=str(temporary),PATH=str(PY.parent)+':'+os.environ.get('PATH',''),CUDA_VISIBLE_DEVICES='',NVIDIA_VISIBLE_DEVICES='void',OPENBLAS_NUM_THREADS='1',OMP_NUM_THREADS='1')
for label,cmd in [('node',[str(NODE),'--test',*map(str,sorted((S/'tests').glob('*.test.mjs')))]),('python',[str(PY),'-m','unittest','discover','-s','tests','-p','test_*.py','-v'])]:
    log=N/'preflight-logs'/('regression-'+label+'.log')
    with log.open('w') as out:rc=subprocess.run(cmd,cwd=S,env=env,stdout=out,stderr=subprocess.STDOUT).returncode
    print(json.dumps({'test':label,'exit':rc,'tail':log.read_text()[-1200:]}),flush=True)
    assert rc==0,'Regression failed: '+label
node=(N/'preflight-logs/regression-node.log').read_text();py=(N/'preflight-logs/regression-python.log').read_text()
nc=int(re.search(r'pass (\d+)',node)[1]);pc=int(re.search(r'Ran (\d+) tests',py)[1])
assert nc>=140 and re.search(r'fail 0\b',node) and re.search(r'\nOK(?: \(skipped=\d+\))?\n',py)
skipped_match=re.search(r'OK \(skipped=(\d+)\)',py);skipped=int(skipped_match[1]) if skipped_match else 0
files={p.relative_to(S).as_posix():sha(p) for p in S.rglob('*') if p.is_file() and '__pycache__' not in p.parts and p.suffix in ['.py','.mjs','.json']}
save(N/'source-lock.json',{'files':files,'version':'KaM-stability-20261029','created':time.time()})
proof={'passed':True,'model_calls':0,'node_tests':nc,'python_tests':pc-skipped,'python_discovered':pc,'python_skipped':skipped,'source_lock_sha256':sha(N/'source-lock.json'),'node_log_sha256':sha(N/'preflight-logs/regression-node.log'),'python_log_sha256':sha(N/'preflight-logs/regression-python.log')}
save(N/'runtime-regression.json',proof)
web=N/'environments/webarena_verified';shutil.copy2(N/'source-lock.json',web/'source-lock.json');shutil.copy2(N/'runtime-regression.json',web/'harness/runtime-regression.json')
log=N/'preflight-logs/web-container-regression.log'
cmd=['docker','run','--rm','--network','none','--runtime','runc','--cpus','2','--memory','2g','--label','owner=lizh639','--label','experiment='+N.name,
    '-e','CUDA_VISIBLE_DEVICES=','-e','NVIDIA_VISIBLE_DEVICES=void','-e','PYTHONPATH=/code:/code/tests','-v',str(S)+':/code:ro','-w','/code','suz-web-ocr-cpu:20261028',
    'python','-m','unittest','test_shopping_login','test_engineering_rerun','test_five_roles','test_route_execution','test_stability','test_stream_transport','test_admission_linux','test_shared_budget','test_gui_controls','test_external_critic','-v']
with log.open('w') as out:rc=subprocess.run(cmd,stdout=out,stderr=subprocess.STDOUT).returncode
container_text=log.read_text();container_ok=rc==0 and '\nOK\n' in container_text
save(N/'preflight-logs/web-container-regression.json',{'passed':container_ok,'exit_code':rc,'model_calls':0,'cpu_only':True,'time':time.time()})
print(json.dumps({'test':'web-container','exit':rc,'tail':log.read_text()[-1800:]}),flush=True);assert container_ok
excluded={'history','accounting','logs','gates','preflight-logs','control','__pycache__','runs','preflights'}
dynamic={'release-lock.json','runtime-ready.json','runtime-regression.json','grader-ready.json','status.json','queue-state.json','dispatch-process.json'}
files={p.relative_to(N).as_posix():sha(p) for p in N.rglob('*') if p.is_file() and not p.is_symlink() and not(set(p.relative_to(N).parts)&excluded) and p.suffix in ['.py','.mjs','.json'] and p.name not in dynamic}
save(N/'release-lock.json',{'files':files,'created':time.time()})
print(json.dumps({'passed':True,'regression':proof,'release_sha256':sha(N/'release-lock.json')}),flush=True)
