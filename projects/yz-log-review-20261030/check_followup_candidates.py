"""Read-only checks for additional protocol inconsistencies; no live models."""
from pathlib import Path
import ast,json,importlib.util
R=Path(__file__).parent;C=R.parent/'KaM-critic-conditions-20261030'
def load(name):
    spec=importlib.util.spec_from_file_location('audit_'+name,C/'python'/(name+'.py'))
    m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m);return m
answer=load('answer_artifact')
tree=ast.parse((C/'python/suz_agent.py').read_text(encoding='utf-8'))
fn=next(x for x in tree.body if isinstance(x,ast.FunctionDef) and x.name=='repair_feedback')
ns={'json':json,'parse_json':json.loads}
exec(compile(ast.Module(body=[fn],type_ignores=[]),'<local repair_feedback>','exec'),ns)
valid_response_goal={'assessments':[{'id':'G1','status':'met','frame_ids':['F2'],
    'evidence_ids':['E2'],'basis':'answer','answer_revision':1,'reason':'dimension read from linked source'}]}
hint=ns['repair_feedback']('critic','review',{'payload':{'frame_id':'F9'}},json.dumps(valid_response_goal),
                          'another assessment needs repair')
negative=dict(task_type='RETRIEVE',status='NOT_FOUND_ERROR',retrieved_data=None)
parsed=answer.proposed_answer('FINAL_ANSWER_JSON: '+json.dumps(negative))
src=(C/'python/suz_agent.py').read_text(encoding='utf-8')
out=dict(
  legacy_critic_repair=dict(proposal_basis='answer',source_frame='F2',current_frame='F9',
    repair_demands_current_visible_result='basis must equal visible_result' in hint,
    valid_basis_rule='hld-critic.mjs accepts revision-bound answer basis with actual linked source screenshots',
    caveat='This specific message is in stage=review; the main HLD verdict path uses stage=verdict.'),
  negative_status=dict(parser_accepts=parsed==negative,
    completion_precheck_demands_success="answer['status']!='SUCCESS'" in src,
    answer_evidence_gate_demands_success="state.proposedAnswer.status==='SUCCESS'" in (C/'src/hld-critic.mjs').read_text(),
    caveat='Accepting a negative answer requires independent evidence and a compatible task goal, not a blanket success override.'),
  hidden_grader_information_used_in_production=False,production_files_changed=False)
(R/'followup-candidates.json').write_text(json.dumps(out,ensure_ascii=False,indent=2),encoding='utf-8')
print(json.dumps(out,ensure_ascii=False,indent=2))
