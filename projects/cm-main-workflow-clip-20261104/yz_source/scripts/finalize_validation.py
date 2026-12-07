"""Record the local repair provenance; never deploy or call a model."""
import hashlib,json,re,shutil
from datetime import datetime,timezone
from pathlib import Path
P=Path(__file__).resolve().parents[1]
old=P.parent/'KM-critic-evidence-repair-20261029'
sha=lambda p:hashlib.sha256(p.read_bytes()).hexdigest()
node=(P/'offline-node.log').read_text(encoding='utf-8-sig')
py=(P/'offline-python.log').read_text(encoding='utf-8-sig')
assert re.search(r'pass\s+89',node) and re.search(r'fail\s+0',node)
assert 'Ran 73 tests' in py and py.rstrip().endswith('OK')
archive=P/'pre-integration-validation';archive.mkdir(exist_ok=True)
for name in ['VALIDATION.json','REPAIR_REPORT.txt','REPAIR_MANIFEST.json']:
    p=P/name
    if p.exists() and not (archive/name).exists():shutil.move(str(p),str(archive/name))
rows=[]
for directory in ['src','python','tests','config','scripts','integrations','vendor/agent_eval_refine']:
    for p in sorted((P/directory).rglob('*')):
        if not p.is_file() or '__pycache__' in p.parts:continue
        relative=p.relative_to(P);before=old/relative
        if before.exists() and sha(before)==sha(p):continue
        rows.append(dict(path=relative.as_posix(),sha256=sha(p),base_sha256=sha(before) if before.exists() else None))
stamp=datetime.now(timezone.utc).isoformat()
(P/'INTEGRATION_MANIFEST.json').write_text(json.dumps(dict(created=stamp,source=str(old),changed_files=rows),indent=2),encoding='utf-8')
report=dict(created=stamp,node_tests=89,node_passed=89,python_tests=73,python_passed=73,
    new_python_tests=16,model_calls=0,gpu_used=False,deployed=False,
    external_critic_integrated=True,critic_backend='agent_eval_refine_km',upstream_commit='0eef6eba80d91d99d99133c319f464d7adf47abe',model_outputs='scripted',desktop_environment='scripted',
    windows_exclusions=['Linux fcntl shared-accounting locks','Linux SIGALRM evaluator guard'],
    logs={x:sha(P/x) for x in ['offline-node.log','offline-python.log']})
(P/'VALIDATION.json').write_text(json.dumps(report,indent=2),encoding='utf-8')
print(json.dumps(dict(changed_files=len(rows),node=89,python=73,model_calls=0,deployed=False)))
