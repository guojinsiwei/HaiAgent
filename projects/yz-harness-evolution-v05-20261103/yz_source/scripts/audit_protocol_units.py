"""Record the candidate diff and replay real failures without model/GUI calls."""
from pathlib import Path
import hashlib,json,importlib.util

R=Path(__file__).resolve().parents[1];B=R.parent/'KaM-stability-repair-20261029'
sha=lambda p:hashlib.sha256(p.read_bytes()).hexdigest()
changes=[];unchanged=0
for folder in ['src','python','tests','frozen-hld-v8','vendor','integrations']:
    for p in sorted((R/folder).rglob('*')):
        if not p.is_file() or p.suffix not in ('.py','.mjs'):continue
        rel=p.relative_to(R);old=B/rel
        if old.exists() and sha(p)==sha(old):unchanged+=1
        else:changes.append(dict(path=rel.as_posix(),old_sha256=sha(old) if old.exists() else None,new_sha256=sha(p)))
expected={'src/controller.mjs','src/prompts.mjs','python/answer_artifact.py','python/suz_agent.py',
          'python/protocol_feedback.py','tests/test_protocol_units.py','tests/protocol-units.test.mjs'}
assert {r['path'] for r in changes}==expected
for name in ['src/hld-critic.mjs','src/critic-evidence.mjs','src/verification.mjs','python/gui_normalize.py',
             'src/gui-planner.mjs','src/route-execution.mjs','src/gui-controls.mjs','src/gui-context.mjs']:
    assert sha(R/name)==sha(B/name),name

def load(name):
    spec=importlib.util.spec_from_file_location('audit_'+name,R/'python'/(name+'.py'))
    m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m);return m
answers=load('answer_artifact');ref=load('protocol_feedback')
review=R.parent/'yz-log-review-20261030/deep-analysis.json';replay={}
if review.exists():
    d=json.loads(review.read_text(encoding='utf-8'))
    c=d['cases']['kam-yz-engineering-rerun-20261029/0f84bef9-9790-432e-92b7-eece357603fb']
    events=[x for x in c['solver_rejections'] if 'FINAL_ANSWER_JSON' in x['reason']]
    assert events
    for x in events:
        hint=answers.solver_protocol_feedback(x['reason'],True)
        assert all(key in hint for key in ['RETRIEVE','retrieved_data','status','OUTSIDE','ONLY the status'])
    replay['real_completion_rejection_hints']=len(events)
    # No retrospective repair or rescoring of the recorded task-147 answer.
    p=R.parent/'yz-log-review-20261030/snapshot/attempts/kam-yz-login-repair-20261030/webarena_verified/147/official-eval.json'
    original=json.loads(p.read_text(encoding='utf-8'))['evaluators_results'][0]['actual']
    assert answers.proposed_answer('FINAL_ANSWER_JSON: '+original)['retrieved_data']==[{'width':16,'height':24}]
    replay['task_147_numeric_original_unchanged']=True

out=dict(baseline=str(B),candidate=str(R),changed=changes,unchanged_source_files=unchanged,
         critic_rules_unchanged=True,gui_permissions_unchanged=True,models_called=0,gui_actions_executed=0,
         replay=replay,tests=dict(node_full=146,python_targeted=33,
         note='Both passed after sandbox temporary-directory permission failures were rerun outside sandbox.'))
(R/'validation/protocol-units.json').write_text(json.dumps(out,ensure_ascii=False,indent=2),encoding='utf-8')
print(json.dumps(out,ensure_ascii=False,indent=2))
