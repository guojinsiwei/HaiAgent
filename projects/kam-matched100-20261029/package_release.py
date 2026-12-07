"""Package public code only. Benchmark login initialization stays on the server."""
import ast, hashlib, json, shutil, tarfile
from pathlib import Path
R=Path(__file__).resolve().parent
S=R.parent/'KaM-agent-eval-critic-20261029'
D=R/'payload'
assert not D.exists()
D.mkdir()
for name in ['src','python','vendor','frozen-hld-v8','tests','config']:
    shutil.copytree(S/name,D/name,ignore=shutil.ignore_patterns('__pycache__','*.pyc','*.log'))
for name in ['package.json','THIRD_PARTY_NOTICES.txt','agent-eval-source-lock.json','hld-source-lock.json','transport-source-lock.json','upstream-lock.json','VALIDATION.json','INTEGRATION_REPORT.txt']:
    shutil.copy2(S/name,D/name)
(D/'scripts').mkdir()
for name in ['test_offline_windows.py','stage_critic_release.py','stage_web_worker.py','offline-demo.mjs']:
    shutil.copy2(S/'scripts'/name,D/'scripts'/name)
pkg=json.loads((D/'package.json').read_text());pkg['name']='kam-gui-agent';pkg['description']='KaM: planner contracts, objective keyframes and Agent-Eval-Refine adapted Critic'
(D/'package.json').write_text(json.dumps(pkg,indent=2)+'\n')
source=(S/'integrations/webarena_verified/web_worker.py').read_text()
node=next(n for n in ast.parse(source).body if isinstance(n,ast.ClassDef) and n.name=='VerifiedBrowser')
lines=source.splitlines(keepends=True)
template=''.join(lines[:node.lineno-1])+"# SERVER_LOCAL_VERIFIED_BROWSER\n"+''.join(lines[node.end_lineno:])
assert 'storage_state' not in template and 'get_by_label' not in template
(D/'web_worker.template.py').write_text(template,encoding='utf-8')
manifest={p.relative_to(D).as_posix():hashlib.sha256(p.read_bytes()).hexdigest() for p in D.rglob('*') if p.is_file()}
(R/'upload-audit.json').write_text(json.dumps(dict(files=manifest,benchmark_credentials_excluded=True,api_credentials_included=False),indent=2))
with tarfile.open(R/'kam-code.tar.gz','w:gz') as t:
    for p in D.rglob('*'):
        if p.is_file():t.add(p,arcname=p.relative_to(D).as_posix())
print(json.dumps(dict(files=len(manifest),archive_bytes=(R/'kam-code.tar.gz').stat().st_size)))
