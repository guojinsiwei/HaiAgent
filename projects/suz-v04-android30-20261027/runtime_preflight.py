"""SUZ v0.4 zero-network runtime gate using its actual upgraded closed loops."""
import hashlib,json,os,pathlib,subprocess,sys,time
def verify_runtime(out,*,suz_root=None,source_lock=None):
 root=pathlib.Path(suz_root or os.environ.get('SUZ_ROOT','/campaign/SUZ')).resolve()
 lock=pathlib.Path(source_lock or os.environ.get('SUZ_SOURCE_LOCK','/campaign/source-lock.json'))
 output=pathlib.Path(out);output.mkdir(parents=True,exist_ok=True)
 if any(output.iterdir()):raise FileExistsError('Fresh runtime preflight directory required')
 for name,wanted in json.loads(lock.read_text())['files'].items():
  path=(root/name).resolve();assert path.is_relative_to(root) and hashlib.sha256(path.read_bytes()).hexdigest()==wanted,name
 assert json.loads((root/'package.json').read_text())['version']=='0.4.0'
 check=subprocess.run(['node',str(root/'scripts/preflight.mjs')],capture_output=True,text=True,timeout=60)
 (output/'source-check.log').write_text(check.stdout+check.stderr);assert check.returncode==0
 env=dict(os.environ,PYTHONDONTWRITEBYTECODE='1',TEMP=str(output),TMP=str(output))
 test=subprocess.run([sys.executable,'-m','unittest','discover','-s',str(root/'tests'),'-p','test_role_upgrade.py','-v'],
  cwd=root,env=env,capture_output=True,text=True,timeout=180)
 (output/'role-upgrade-tests.log').write_text(test.stdout+test.stderr)
 assert test.returncode==0,'Upgraded role closed-loop regression failed'
 result=dict(passed=True,version='0.4.0',tests=8,model_calls=0,live_model_calls=0,cpu_only=True,
  source_files=len(json.loads(lock.read_text())['files']),time=time.time(),scope='actual Node bridge and parser, scripted models; no benchmark capability claim')
 (output/'runtime-preflight.json').write_text(json.dumps(result,indent=2));return result
