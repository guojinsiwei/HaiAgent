"""Record the local repair provenance; never deploy or call a model."""
import hashlib,json,re,shutil
from datetime import datetime,timezone
from pathlib import Path
P=Path(__file__).resolve().parents[1]
old=P.parent/'SUZ-planner-evidence-20261028'
sha=lambda p:hashlib.sha256(p.read_bytes()).hexdigest()
node=(P/'offline-node.log').read_text(encoding='utf-8-sig')
py=(P/'offline-python.log').read_text(encoding='utf-8-sig')
assert re.search(r'pass\s+89',node) and re.search(r'fail\s+0',node)
assert 'Ran 57 tests' in py and py.rstrip().endswith('OK')
archive=P/'inherited-validation';archive.mkdir(exist_ok=True)
for name in ['VALIDATION.json','UPGRADE_PROVENANCE.json','source-manifest.json','browser-web-validation.txt','node-validation.txt','ocr-validation.txt','python-validation.txt','ocr-web-validation.txt']:
    p=P/name
    if p.exists() and not (archive/name).exists():shutil.move(str(p),str(archive/name))
rows=[]
for directory in ['src','python','tests','config','scripts','integrations']:
    for p in sorted((P/directory).rglob('*')):
        if not p.is_file() or '__pycache__' in p.parts:continue
        relative=p.relative_to(P);before=old/relative
        if before.exists() and sha(before)==sha(p):continue
        rows.append(dict(path=relative.as_posix(),sha256=sha(p),base_sha256=sha(before) if before.exists() else None))
stamp=datetime.now(timezone.utc).isoformat()
(P/'REPAIR_MANIFEST.json').write_text(json.dumps(dict(created=stamp,source=str(old),changed_files=rows),indent=2),encoding='utf-8')
report=dict(created=stamp,node_tests=89,node_passed=89,python_tests=57,python_passed=57,
    new_node_tests=17,new_python_tests=8,model_calls=0,gpu_used=False,deployed=False,
    external_critic_integrated=False,model_outputs='scripted',desktop_environment='scripted',
    windows_exclusions=['Linux fcntl shared-accounting locks','Linux SIGALRM evaluator guard'],
    logs={x:sha(P/x) for x in ['offline-node.log','offline-python.log']})
(P/'VALIDATION.json').write_text(json.dumps(report,indent=2),encoding='utf-8')
print(json.dumps(dict(changed_files=len(rows),node=89,python=57,model_calls=0,deployed=False)))
