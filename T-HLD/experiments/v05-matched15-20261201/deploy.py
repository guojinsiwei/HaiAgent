from pathlib import Path
import hashlib,json,py_compile,shutil,socket,tarfile
R=Path(__file__).resolve().parent
S=Path('/mnt/data3/surf3/t-hld-repair05-20261130')
P=Path('/mnt/data3/surf3/t-hld-correctness15-20261130')
assert socket.gethostname()=='l20-G8600-V7'
assert not (R/'ready.json').exists()
proof=json.loads((S/'REPAIR-READY.json').read_text())
assert proof['version']=='0.5.0' and proof['linux_tests']==75
for name,digest in proof['hashes'].items():
 assert hashlib.sha256((S/name).read_bytes()).hexdigest()==digest,name
 shutil.copy2(S/name,R/name)
for name in ['coordinator.py','environment_start.py','storage_guard.py','migrated_proxy.py','historical-hld.json']:
 shutil.copy2(P/name,R/name)
for name in ['venv','tools']:(R/name).symlink_to((P/name).resolve(),target_is_directory=True)
ready=json.loads((P/'ready.json').read_text())
assert len(ready['tasks'])==15
for spec in ready['tasks']:
 for name,digest in spec['task_pins'].items():
  assert hashlib.sha256((Path(spec['base'])/'dependencies/official/tasks'/spec['task']/name).read_bytes()).hexdigest()==digest
for file in R.glob('*.py'):py_compile.compile(str(file),doraise=True)
with tarfile.open(R/'runtime.tar.gz') as tar:
 entry=tar.extractfile('thld-entry.mjs').read().decode()
 assert "version:'T-HLD-0.5.0'" in entry and 'maxRequests' not in entry
 assert '/opt/kz-python/bin/python3' in entry
 assert not any('/maintenance/' in name or 'deep-hld' in name or 'deep-new' in name for name in tar.getnames())
 assert 'this.records.length >=' not in tar.extractfile('thld/src/dsh.mjs').read().decode()
ready.update(method='T-HLD-0.5.0',total_tasks=15,fresh_tasks=15,concurrency=5,max_requests=None,
 campaign_microcny=120000000,source_sha256=json.loads((S/'T-HLD/verification/offline.json').read_text())['sourceHashes'],
 changes_from_hld=['No model-call count ceiling; all calls still metered','Public portable Python matches historical HLD archive','External sshpass verifier prerequisite staged; assertions unchanged'],
 original_campaigns_remain_stopped=True,automatic_paid_retries=False)
for name in ['state','logs']:(R/name).mkdir()
ready['deployment_sha256']={name:hashlib.sha256((R/name).read_bytes()).hexdigest() for name in ['runtime.tar.gz','python-runtime.tar.gz','agents.py','entry_harbor.py','worker.py','coordinator.py','environment_start.py','storage_guard.py','migrated_proxy.py','preflight_guard.py','verifier_prerequisite.py']}
(R/'ready.json').write_text(json.dumps(ready,indent=2))
print(json.dumps(dict(deployed=True,method=ready['method'],tasks=[s['task'] for s in ready['tasks']],concurrency=5,max_requests=None,paid_calls=0)))
