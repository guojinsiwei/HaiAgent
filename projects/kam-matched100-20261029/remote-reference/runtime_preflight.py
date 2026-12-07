"""Per-worker zero-model source and immutable regression receipt check."""
import hashlib,json,os
from pathlib import Path
def verify_runtime(out,*,suz_root=None,source_lock=None):
 root=Path(suz_root or os.environ.get('SUZ_ROOT','/campaign/SUZ')).resolve()
 lock=Path(source_lock or os.environ.get('SUZ_SOURCE_LOCK','/campaign/source-lock.json'))
 for name,want in json.loads(lock.read_text())['files'].items():
  f=(root/name).resolve();assert f.is_relative_to(root) and hashlib.sha256(f.read_bytes()).hexdigest()==want,name
 proof=json.loads(Path(__file__).with_name('runtime-regression.json').read_text())
 assert proof['passed'] and proof['model_calls']==0 and proof['source_lock_sha256']==hashlib.sha256(lock.read_bytes()).hexdigest()
 assert json.loads((root/'package.json').read_text())['version']=='0.5.0'
 output=Path(out);output.mkdir(parents=True,exist_ok=True)
 value=dict(passed=True,model_calls=0,cpu_only=True,immutable_regression=proof,source_files=len(json.loads(lock.read_text())['files']))
 (output/'runtime-preflight.json').write_text(json.dumps(value,indent=2));return value
