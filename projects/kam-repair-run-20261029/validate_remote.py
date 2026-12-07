from pathlib import Path
import glob,hashlib,json,os,re,subprocess,sys,time
N=Path('/data/share/lizh639/kam-repair-run-20261029');S=N/'SUZ'
PY=N.parent/'suz-osworld20-20261023/.venv/bin/python';NODE=PY.parent/'node'
def save(p,x):p.write_text(json.dumps(x,indent=2))
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
env=dict(os.environ,PATH=str(PY.parent)+':'+os.environ.get('PATH',''),CUDA_VISIBLE_DEVICES='',NVIDIA_VISIBLE_DEVICES='void')
for label,cmd in [('node',[str(NODE),'--test',*map(str,sorted((S/'tests').glob('*.test.mjs')))]),('python',[str(PY),'-m','unittest','discover','-s','tests','-p','test_*.py','-v'])]:
    if '--freeze-only' in sys.argv:continue
    logfile=N/'preflight-logs'/('regression-'+label+'.log')
    with logfile.open('w') as log:rc=subprocess.run(cmd,cwd=S,env=env,stdout=log,stderr=subprocess.STDOUT).returncode
    data=logfile.read_text();print(json.dumps(dict(test=label,exit=rc,tail=data[-1200:])),flush=True)
    assert rc==0,label+' regression failed'
node=(N/'preflight-logs/regression-node.log').read_text();py=(N/'preflight-logs/regression-python.log').read_text()
nc=int(re.search(r'pass (\d+)',node)[1]);pc=int(re.search(r'Ran (\d+) tests',py)[1]);assert nc>=89 and pc>=73
assert re.search(r'fail 0\b',node) and '\nOK\n' in py and 'FAILED (' not in py
files={p.relative_to(S).as_posix():sha(p) for p in S.rglob('*') if p.is_file() and '__pycache__' not in p.parts and p.suffix in ['.py','.mjs','.json']}
save(N/'source-lock.json',dict(files=files,version='KaM-agent-eval-20261029',created=time.time()))
proof=dict(passed=True,model_calls=0,node_tests=nc,python_tests=pc,source_lock_sha256=sha(N/'source-lock.json'),node_log_sha256=sha(N/'preflight-logs/regression-node.log'),python_log_sha256=sha(N/'preflight-logs/regression-python.log'))
save(N/'runtime-regression.json',proof)
web=N/'environments/webarena_verified'
import shutil
shutil.copy2(N/'source-lock.json',web/'source-lock.json');shutil.copy2(N/'runtime-regression.json',web/'harness/runtime-regression.json')
excluded={'history','accounting','logs','gates','preflight-logs','control','__pycache__','runs','preflights'}
dynamic={'release-lock.json','runtime-ready.json','runtime-regression.json','grader-ready.json','status.json','queue-state.json','dispatch-process.json'}
files={p.relative_to(N).as_posix():sha(p) for p in N.rglob('*') if p.is_file() and not p.is_symlink() and not (set(p.relative_to(N).parts)&excluded) and p.suffix in ['.py','.mjs','.json'] and p.name not in dynamic}
save(N/'release-lock.json',dict(files=files,created=time.time()))
print(json.dumps(dict(regression=proof,release_sha256=sha(N/'release-lock.json'))),flush=True)

