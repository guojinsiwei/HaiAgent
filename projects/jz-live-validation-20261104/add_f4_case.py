"""Declare supplemental native dispatch checks before probing or paid arms."""
from pathlib import Path
import json
R=Path(__file__).resolve().parent
out=R/'workflow-evaluation-r6'
assert not (out/'worker/background-state.json').exists(),'Suite is immutable once worker starts'
p=R/'validation-source-task2-enforce/frozen-F4'
s=json.loads((p/'controller.json').read_bytes())
assert s['current']=='F4' and s['contractReady'] is True and len(s['feedback'])==2
suite=json.loads((out/'suite.json').read_bytes())
assert len(suite['local_cases'])==2
suite['local_cases'].append({'case_id':'batch-conversion-dispatch-F4','task_id':s['taskId'],'kind':'normal',
    'role':'main_workflow','intervention_scope':'main_workflow','fixture_dir':str(p),
    'expect':{'checks':[
        {'path':'state.mainWorkflowExecution.status','equals':'waiting_observation'},
        {'path':'state.pendingAction.frame','equals':'F4'},
        {'path':'state.feedback.1.latest_action.evidence_id','equals':'E3'},
        {'path':'state.feedback.1.latest_action.outcome','equals':'effective'}]}})
(out/'suite.json').write_text(json.dumps(suite,indent=2))
with (out/'ASSERTIONS.txt').open('a') as stream:
    stream.write('\nR6 supplemental F4 (fixed before worker and paid calls): screenshot shows Settings Power page; goal Large Text not complete. Test only native dispatch/handoff at batch-conversion boundary, preserves previous accepted E3 feedback and stops before new GUI observation. It does not grade the semantic correctness of the next action. Original F1/F3 semantic checks and independent official task scoring are unchanged.\n')
print(json.dumps({'added':'batch-conversion-dispatch-F4','paid_calls':0,'original_checks_preserved':True}))
