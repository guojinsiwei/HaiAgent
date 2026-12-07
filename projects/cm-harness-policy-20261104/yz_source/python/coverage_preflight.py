"""No-model local preflight using the paid runner's exact input boundary.

This module never instantiates a meter, imports an action adapter, or runs a
role. The only subprocess is the frozen, observation-free controller bridge.
"""
import argparse
import json
from pathlib import Path

from evaluation_runner import prepare_local_input, validate_request, write_json


def preflight(request):
    validate_request(request)
    if request['task_level'] or not request['allow_live']:
        raise ValueError('coverage requires strict archived local inputs')
    output=Path(request['output_dir'])
    prepared=prepare_local_input(request,output)
    try:
        # Only immutable request/context artifacts are produced. No call boundary
        # or test callback exists in this helper.
        result={'schema_version':1,'producer':'native_local_input_preflight',
                'task_id':request['case']['task_id'],'role':request['case']['role'],
                'runtime_sha256':request['runtime_sha256'],'policy_id':request['version']['policy_id'],
                'original_request_equivalent':True,'model_calls':0,'gui_actions':0}
        if request['case'].get('intervention_scope')=='execution_policy':
            result['intervention_scope']='execution_policy'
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
