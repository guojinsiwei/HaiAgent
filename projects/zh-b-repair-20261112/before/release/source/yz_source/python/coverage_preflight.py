"""No-model local preflight using the paid runner's exact input boundary.

This module never instantiates a paid meter or runs a GUI action. Workflow
coverage replays frozen raw role outputs through the native role gates to reach
the real hook; it stops before the graph's first new model call.
"""
import argparse
import json
from pathlib import Path

try:
    from .evaluation_runner import prepare_local_input, validate_request, write_json, run_frozen_workflow
except ImportError:
    from evaluation_runner import prepare_local_input, validate_request, write_json, run_frozen_workflow


def preflight(request):
    validate_request(request)
    if request['task_level'] or not request['allow_live']:
        raise ValueError('coverage requires strict archived local inputs')
    output=Path(request['output_dir'])
    if request['case'].get('intervention_scope')=='main_workflow':
        from python.main_workflow_evaluation import main_preflight
        return main_preflight(request,output)
    prepared=prepare_local_input(request,output)
    try:
        # Only immutable request/context artifacts are produced. No call boundary
        # or test callback exists in this helper.
        result={'schema_version':1,'producer':'native_local_input_preflight',
                'task_id':request['case']['task_id'],'role':request['case']['role'],
                'runtime_sha256':request['runtime_sha256'],'policy_id':request['version']['policy_id'],
                'original_request_equivalent':True,'model_calls':0,'gui_actions':0}
        if request['case'].get('intervention_scope') in ('execution_policy','workflow'):
            result['intervention_scope']=request['case']['intervention_scope']
        if request['case'].get('intervention_scope')=='workflow':
            # Replay the archived ordinary-role responses, including original
            # repair failures. This reproduces the real hook after required
            # roles without inventing a trigger or consuming a model budget.
            name='workflow-prefix.json'
            if name not in prepared['manifest']['files']:
                raise ValueError('workflow coverage requires frozen workflow-prefix.json raw role outputs')
            rows=json.loads((prepared['fixture']/name).read_bytes())
            if not isinstance(rows,list) or not 1<=len(rows)<=16 or any(
                    not isinstance(row,dict) or set(row)!={'role','output'} or
                    row['role'] not in ('planner','monitor','converter') or not isinstance(row['output'],str)
                    for row in rows):
                raise ValueError('invalid archived workflow prefix')
            from python.runtime import RunStop
            class ArchivedOutputs:
                def __init__(self):self.index=0
                def complete(self,role,payload):
                    if self.index>=len(rows) or rows[self.index]['role']!=role:
                        raise RunStop('archived prefix cannot reach the native before_solver boundary')
                    row=rows[self.index];self.index+=1
                    return row['output']
            archived=ArchivedOutputs()
            prefix=run_frozen_workflow(prepared,output,archived,prefix_only=True)
            if archived.index!=len(rows):
                raise ValueError('archived workflow prefix contains unconsumed role outputs')
            write_json(output/'workflow-preflight.json',prefix)
        write_json(output/'preflight-result.json',result)
        return result
    finally:
        prepared['bridge'].close()


if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('--request',required=True)
    args=parser.parse_args()
    request=json.loads(Path(args.request).read_bytes())
    try:
        print(json.dumps({'ok':True,'result':preflight(request)}))
    except Exception as error:
        print(json.dumps({'ok':False,'error':str(error)}))
        raise SystemExit(1)
