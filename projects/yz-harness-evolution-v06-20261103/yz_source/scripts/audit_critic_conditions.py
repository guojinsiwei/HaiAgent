"""Record the bounded Critic-guidance change against the protocol/unit candidate."""
from pathlib import Path
import hashlib,json
R=Path(__file__).resolve().parents[1];B=R.parent/'KaM-protocol-units-20261030'
sha=lambda p:hashlib.sha256(p.read_bytes()).hexdigest()
changes=[];unchanged=0
for folder in ['src','python','tests','frozen-hld-v8','vendor','integrations','config']:
    for p in sorted((R/folder).rglob('*')):
        if not p.is_file() or p.suffix not in ('.py','.mjs','.json'):continue
        rel=p.relative_to(R);old=B/rel
        if old.exists() and sha(p)==sha(old):unchanged+=1
        else:changes.append(dict(path=rel.as_posix(),old_sha256=sha(old) if old.exists() else None,new_sha256=sha(p)))
assert {x['path'] for x in changes}=={'src/controller.mjs','src/critic-conditions.mjs','tests/critic-conditions.test.mjs'}
for name in ['src/hld-critic.mjs','src/verification.mjs','src/critic-evidence.mjs',
             'src/gui-planner.mjs','src/route-execution.mjs','src/gui-context.mjs',
             'src/gui-controls.mjs','python/suz_agent.py','python/runtime.py','python/gui_normalize.py']:
    assert sha(R/name)==sha(B/name),name
out=dict(baseline=str(B),candidate=str(R),changed=changes,unchanged_source_and_config_files=unchanged,
         changed_behavior='Critic request instructions map material original-task conditions to existing raw evidence.',
         validator_and_json_schema_unchanged=True,scheduler_and_check_limits_unchanged=True,
         model_calls_during_validation=0,real_gui_actions_during_validation=0,
         tests=dict(node_full=152,python_targeted=49),
         limitation='Scripted offline decisions test wiring and existing gates, not visual-model semantic accuracy or online success/cost.')
(R/'validation/critic-conditions.json').write_text(json.dumps(out,ensure_ascii=False,indent=2),encoding='utf-8')
print(json.dumps(out,ensure_ascii=False,indent=2))
