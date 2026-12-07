"""Build a clean runtime only. Never creates a queue, VM or model request."""
from pathlib import Path
import hashlib,json,shutil,tarfile
R=Path('/mnt/data3/surf3/t-hld-repair05-20261130');project=R/'T-HLD'
assert (R/'USER-STOP').exists()
verification=json.loads((project/'verification/offline.json').read_text())
assert verification['version']=='0.5.0' and verification['passed']==75 and not verification['failed']
for name,digest in verification['sourceHashes'].items():assert hashlib.sha256((project/name).read_bytes()).hexdigest()==digest
assert not (R/'runtime.tar.gz').exists()
with tarfile.open(R/'runtime.tar.gz','w:gz',dereference=True) as tar:
 for p in project.iterdir():
  if p.name=='maintenance':continue
  tar.add(p,arcname='thld/'+p.name)
 tar.add('/mnt/data3/surf3/t-hld-correctness15-20261130/offline-runtime/node/bin/node',arcname='node/bin/node')
 tar.add(project/'maintenance/20261130-stop-audit/runtime-entry.mjs',arcname='thld-entry.mjs')
for src,dst in [('agents-repaired.py','agents.py'),('entry-repaired.py','entry_harbor.py'),('worker-repaired.py','worker.py'),('preflight_guard.py','preflight_guard.py'),('verifier_prerequisite.py','verifier_prerequisite.py')]:
 shutil.copy2(project/'maintenance/20261130-stop-audit'/src,R/dst)
shutil.copy2('/mnt/data3/surf3/t-hld-repair04-20261130/prerequisites/python-runtime.tar.gz',R/'python-runtime.tar.gz')
proof=dict(version='0.5.0',stopped=True,queue_created=False,model_calls=0,linux_tests=verification['passed'],
 hashes={n:hashlib.sha256((R/n).read_bytes()).hexdigest() for n in ['runtime.tar.gz','python-runtime.tar.gz','agents.py','entry_harbor.py','worker.py','preflight_guard.py','verifier_prerequisite.py']},
 requirements='Future fresh deployment must copy storage/environment/migrated_proxy infrastructure, pin tasks, preflight, and obtain explicit launch authorization. Do not resume old stopped attempts.')
(R/'REPAIR-READY.json').write_text(json.dumps(proof,indent=2));print(json.dumps(proof))
