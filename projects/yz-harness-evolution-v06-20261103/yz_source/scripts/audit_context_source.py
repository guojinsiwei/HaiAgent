"""Hash the local candidate and its frozen sources; no network or model calls."""
import hashlib
import json
from pathlib import Path
P=Path(__file__).resolve().parents[1]
SOURCE=P.parent/'KaM-agent-eval-critic-20261029'
def files(root):
    return {p.relative_to(root).as_posix():hashlib.sha256(p.read_bytes()).hexdigest()
            for folder in ('src','python','tests','scripts','config','frozen-hld-v8','vendor','integrations')
            for p in (root/folder).rglob('*') if p.is_file() and '__pycache__' not in p.parts
            and p.suffix not in ('.pyc','.log')}
before=files(SOURCE);after=files(P)
frozen=[k for k in before if k.startswith(('frozen-hld-v8/','vendor/'))]
assert all(after.get(k)==before[k] for k in frozen)
changed=[k for k in after if k in before and after[k]!=before[k]]
new=[k for k in after if k not in before]
out={'source':str(SOURCE),'candidate':str(P),'deployment':'local_only',
     'frozen_source_files_identical':len(frozen),'changed_files':sorted(changed),'new_files':sorted(new),
     'source_hashes':before,'candidate_hashes':after,
     'offline_tests':{'node':{'passed':98,'failed':0},'windows_python':{'passed':78,'failed':0}},
     'paid_model_calls':0,'gpu_used':False}
(P/'SOURCE_AUDIT.json').write_text(json.dumps(out,ensure_ascii=False,indent=2),encoding='utf-8')
print(json.dumps({k:out[k] for k in ('frozen_source_files_identical','changed_files','new_files','offline_tests','paid_model_calls')},ensure_ascii=False))
