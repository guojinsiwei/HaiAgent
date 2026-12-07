from pathlib import Path
import hashlib,json,os,sys,tarfile
R=Path(__file__).resolve().parent
ready=json.loads((R/'ready.json').read_text())
os.environ['THLD_BENCH_ROOT']=ready['tasks'][0]['base']
sys.path.insert(0,str(R))
import entry_harbor,verifier_setup,lifecycle_guard
assert verifier_setup.thld_prerequisite_installed
import verifier_prerequisite
assert hashlib.sha256(verifier_prerequisite.SOURCE.read_bytes()).hexdigest()==verifier_prerequisite.DIGEST
for n,h in ready['deployment_sha256'].items():assert hashlib.sha256((R/n).read_bytes()).hexdigest()==h,n
proof=dict(entry_imported=True,verifier_prerequisite_loaded=True,portable_python_verified=True,model_calls=0,vm_created=0)
(R/'ENTRY-VERIFY.json').write_text(json.dumps(proof,indent=2));print(json.dumps(proof))
