"""Fresh six-task pilot using the reviewed repair and unchanged benchmark host."""
from pathlib import Path
import hashlib,json,py_compile,shutil,socket,tarfile
R=Path(__file__).resolve().parent
S=Path('/mnt/data3/surf3/t-hld-repair053-20261201')
P=Path('/mnt/data3/surf3/t-hld-v05-matched15-20261201')
E=Path('/mnt/data3/surf3/t-hld-v05-extra15-20261201')
TASKS=['portfolio-optimization','tune-mjcf','largest-eigenval','model-extraction-relu-logits','dna-assembly','regex-chess']
assert socket.gethostname()=='l20-G8600-V7' and not (R/'ready.json').exists()
proof=json.loads((S/'REPAIR-READY.json').read_text())
assert proof['version']=='0.5.3' and proof['linux_tests']==83 and proof['stopped']
assert hashlib.sha256((S/'runtime.tar.gz').read_bytes()).hexdigest()==proof['runtime_sha256']
for n,h in proof['source_hashes'].items():assert hashlib.sha256((S/'T-HLD'/n).read_bytes()).hexdigest()==h
shutil.copy2(S/'runtime.tar.gz',R/'runtime.tar.gz')
parent=json.loads((P/'ready.json').read_text());extra=json.loads((E/'ready.json').read_text())
for n in ['python-runtime.tar.gz','agents.py','entry_harbor.py','worker.py','environment_start.py','storage_guard.py','migrated_proxy.py','preflight_guard.py','verifier_prerequisite.py']:
 assert hashlib.sha256((P/n).read_bytes()).hexdigest()==parent['deployment_sha256'][n],n
 shutil.copy2(P/n,R/n)
for n in ['venv','tools']:(R/n).symlink_to((P/n).resolve(),target_is_directory=True)
specs={s['task']:s for s in parent['tasks']+extra['tasks']};chosen=[specs[t] for t in TASKS]
for spec in chosen:
 for n,h in spec['task_pins'].items():assert hashlib.sha256((Path(spec['base'])/'dependencies/official/tasks'/spec['task']/n).read_bytes()).hexdigest()==h
history={r['task']:r for root in [P,E] for r in json.loads((root/'historical-hld.json').read_text())}
(R/'historical-hld.json').write_text(json.dumps([history[t] for t in TASKS],indent=2))
for name in ['state','logs']:(R/name).mkdir()
for file in R.glob('*.py'):py_compile.compile(str(file),doraise=True)
with tarfile.open(R/'runtime.tar.gz') as tar:
 entry=tar.extractfile('thld-entry.mjs').read().decode();src=tar.extractfile('thld/src/dsh.mjs').read().decode()
 assert "version:'T-HLD-0.5.3'" in entry and 'maxRequests:400' in entry
 assert 'this.records.length>=this.limits.maxRequests' in src
 assert '/opt/kz-python/bin/python3' in entry
 assert not any('/maintenance/' in n or 'deep-hld' in n or 'deep-new' in n for n in tar.getnames())
ready=dict(parent);ready.update(method='T-HLD-0.5.3',tasks=chosen,total_tasks=6,fresh_tasks=6,concurrency=5,
 max_requests=400,campaign_microcny=48000000,source_sha256=proof['source_hashes'],
 selection='Six previously replayed loop cases; four historical HLD successes and two HLD-failure controls. Diagnostic cohort, no full-TB2 claim.',
 changes_from_previous=['Restore explicit shared400 model-request ceiling by user instruction','Retain 0.5.2 loop recovery and diagnostic-wrapper identity repair'],
 original_campaigns_remain_stopped=True,automatic_paid_retries=False,
 limits=dict(maxRequests=400,maxTools=600,maxTokens=None,timeoutMs=7200000,requestTimeoutMs=180000,maxOutputTokens=16384,auxiliaryMaxOutputTokens=16384,inputCeilingTokens=128000,maxCostMicroCny=8000000))
names=['runtime.tar.gz','python-runtime.tar.gz','agents.py','entry_harbor.py','worker.py','coordinator.py','environment_start.py','storage_guard.py','migrated_proxy.py','preflight_guard.py','verifier_prerequisite.py']
ready['deployment_sha256']={n:hashlib.sha256((R/n).read_bytes()).hexdigest() for n in names}
(R/'ready.json').write_text(json.dumps(ready,indent=2))
print(json.dumps(dict(deployed=True,root=str(R),method=ready['method'],tasks=TASKS,concurrency=5,maxRequests=400,paid_calls=0)))
