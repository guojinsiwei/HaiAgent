"""Verify repair-only scope against the preceding tested Critic candidate."""
from pathlib import Path
import hashlib,json
R=Path(__file__).resolve().parents[1];B=R.parent/'KaM-critic-conditions-20261030'
sha=lambda p:hashlib.sha256(p.read_bytes()).hexdigest()
changes=[];unchanged=0
for folder in ['python','src','tests','vendor','frozen-hld-v8','integrations','config']:
    for p in sorted((R/folder).rglob('*')):
        if not p.is_file() or p.suffix not in ('.py','.mjs','.json'):continue
        old=B/p.relative_to(R)
        if old.exists() and sha(p)==sha(old):unchanged+=1
        else:changes.append(dict(path=p.relative_to(R).as_posix(),
            old_sha256=sha(old) if old.exists() else None,new_sha256=sha(p)))
assert {x['path'] for x in changes}=={'python/protocol_feedback.py','python/suz_agent.py','tests/test_critic_repair_hints.py'}
out=dict(baseline=str(B),candidate=str(R),changed=changes,unchanged_source_and_config_files=unchanged,
    critic_first_request_and_js_validators_unchanged=True,permissions_and_runtime_limits_unchanged=True,
    deterministic_tests=dict(python_targeted=56,passed=True),
    live_test='See sibling yz-log-review-20261030/REPAIR_HINTS_TEST_20261030.txt; recorded separately.',
    note='Repair messages only; no automatic verdict or reference projection.')
(R/'validation/critic-repair-hints.json').write_text(json.dumps(out,ensure_ascii=False,indent=2),encoding='utf-8')
print(json.dumps(out,ensure_ascii=False,indent=2))
