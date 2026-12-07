"""Fresh runtime and grading checks plus exact unchanged-environment evidence."""
from pathlib import Path
import hashlib,importlib.util,json,os,subprocess,sys,time
import psutil
P=Path('/data/share/lizh639');O=P/'kam-yz-engineering-rerun-20261029';N=P/'kam-yz-login-repair-20261030'
PY=P/'suz-osworld20-20261023/.venv/bin/python'
os.environ.update(PATH=str(PY.parent)+':'+os.environ.get('PATH',''),TMPDIR='/dev/shm/kam-login-validation-lizh639-20261030',
    TMP='/dev/shm/kam-login-validation-lizh639-20261030',TEMP='/dev/shm/kam-login-validation-lizh639-20261030',
    CUDA_VISIBLE_DEVICES='',NVIDIA_VISIBLE_DEVICES='void')
# Cancel only our earlier broad read-only size census, which has become slow.
for proc in psutil.process_iter(['pid','cmdline','uids']):
    cmd=proc.info['cmdline'] or []
    if len(cmd)>=3 and cmd[1]=='-c' and 'docker ps -a --size --filter label=owner=lizh639' in cmd[2]:
        assert proc.info['uids'].real==os.getuid()
        descendants=proc.children(recursive=True);proc.terminate()
        for child in descendants:
            try:child.terminate()
            except psutil.NoSuchProcess:pass
if '--cancel-size-census-only' in sys.argv:
    print('Read-only size census cancelled; experiment workers untouched.')
    raise SystemExit(0)
def read(p):return json.loads(p.read_text())
def gate(root):
    s=importlib.util.spec_from_file_location('gate_'+root.name,root/'release_gate.py');m=importlib.util.module_from_spec(s);s.loader.exec_module(m);return m.verify()
oldrelease=gate(O);release=gate(N)
def normalized(p):return p.read_bytes().replace(O.name.encode(),b'CAMPAIGN').replace(N.name.encode(),b'CAMPAIGN')
changed=[];checked=[]
for p in (O/'SUZ').rglob('*'):
    if not p.is_file() or '__pycache__' in p.parts or p.suffix not in ['.py','.mjs','.json']:continue
    rel=p.relative_to(O/'SUZ');q=N/'SUZ'/rel
    if normalized(p)!=normalized(q):changed.append(rel.as_posix())
    else:checked.append(rel.as_posix())
assert sorted(changed)==['integrations/webarena_verified/web_worker.py','python/request_gate.py','tests/test_admission_linux.py'],changed
environment_files=[]
for b in ['osworld','webarena_verified']:
    root=O/'environments'/b
    for filename in ['model-config.json','task-manifest.json']:
        assert normalized(root/filename)==normalized(N/'environments'/b/filename),b+'/'+filename
    for p in root.rglob('*.py'):
        rel=p.relative_to(root)
        if p.is_symlink() or any(parent.is_symlink() for parent in p.parents if parent!=root) or set(rel.parts)&{'runs','preflights','preflight','__pycache__'}:continue
        if rel.as_posix()=='harness/web_worker.py':continue
        q=N/'environments'/b/rel;assert normalized(p)==normalized(q),str(rel)
        environment_files.append(str(Path(b)/rel))
auth=read(N/'history/shopping-login-validation.json');assert auth['passed'] and auth['model_calls']==0
for rel,digest in auth['verified_files'].items():assert hashlib.sha256((N/rel).read_bytes()).hexdigest()==digest
sys.path[:0]=[str(N),str(N/'SUZ')];from runtime_preflight import verify_runtime
runtime=verify_runtime(N/'history/fresh-runtime',suz_root=N/'SUZ',source_lock=N/'source-lock.json')
assert runtime['passed'] and runtime['model_calls']==0
env=dict(os.environ,TMPDIR='/dev/shm/kam-login-validation-lizh639-20261030',CUDA_VISIBLE_DEVICES='',NVIDIA_VISIBLE_DEVICES='void')
with (N/'preflight-logs/official-grader-check.log').open('w') as log:
    grader_python=P/'opencua-baseline-516-20261026/webarena_verified/.venv/bin/python'
    result=subprocess.run([str(grader_python),str(N/'preflight_web_grader.py')],cwd=N,env=env,stdout=log,stderr=subprocess.STDOUT)
assert result.returncode==0
proof={'passed':True,'time':time.time(),'model_calls':0,'fresh_runtime':runtime,'changed_prior_source_files':changed,
    'unchanged_source_files':len(checked),'unchanged_environment_files':environment_files,'shopping_authentication':auth,
    'official_grader_positive_negative_rechecked':True,'reference_release':oldrelease,'release':release}
(N/'history/environment-equivalence.json').write_text(json.dumps(proof,indent=2))
for b in ['osworld','webarena_verified']:
    prior=read(O/'gates'/(b+'.json'));assert prior['passed'] and prior['release_sha256']==oldrelease['release_sha256']
    current={**release,'benchmark':b,'time':time.time(),'verification':'fresh-runtime-and-unchanged-environment-equivalence',
        'reference_real_environment_gate':prior,'equivalence_proof':str(N/'history/environment-equivalence.json')}
    if b=='webarena_verified':current['real_shopping_authentication']=str(N/'history/shopping-login-validation.json')
    (N/'gates'/(b+'.json')).write_text(json.dumps(current,indent=2))
print(json.dumps({'passed':True,'release':release,'unchanged_source_files':len(checked),'unchanged_environment_files':len(environment_files),'changed':changed}))
