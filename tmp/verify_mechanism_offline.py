"""Diagnostic reproductions; no model API or production state mutation."""
import importlib.util
import json
import sys
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
RELEASE = ROOT/'releases/lean-exploration-v18.1'
sys.path[:0] = [str(RELEASE/'src'), str(RELEASE/'tests')]
from test_lean import LeanTests, run_action, SUBMIT
from bestfgs.lean_protocol import LeanConfig, ACTION_SYSTEM, ADVISOR_SYSTEM
from bestfgs.prompt_views import classify
from bestfgs.retrac_adapter import OpenAICompatibleJSONClient, RetracModelConfig
from bestfgs.lean_memory import Memories

results={}
case=LeanTests()
try:
    config=LeanConfig(max_turns=30,max_tools=25)
    plain=[run_action('cat','file.txt')]*14+[SUBMIT]
    wrapped=[run_action('bash','-lc','cd /app && cat file.txt')]*14+[SUBMIT]
    a=case.exercise(plain,[{'alternatives':[]}],config)
    b=case.exercise(wrapped,[{'alternatives':[]}],config)
    results['diagnostic_trigger']={'plain_category':classify(plain[0]['argv']),
        'wrapped_category':classify(wrapped[0]['argv']),
        'plain_advisor_calls':a[0]['advisor_rounds'],'wrapped_advisor_calls':b[0]['advisor_rounds']}
    assert (a[0]['advisor_rounds'],b[0]['advisor_rounds'])==(1,0)

    response={'alternatives':[{'hypothesis':'A valid hypothesis','check':'A useful check',
        'difference':'Different from previous attempts','evidence_ids':['E1','E2','E3','E4']}]}
    actions=[run_action('read')]*4+[{'action':'consult','question':'Inspect current evidence'},SUBMIT]
    c=case.exercise(actions,[response])
    results['advisor_four_visible_ids']={'visible':[x['id'] for x in c[3].prompts[0]['fixed_context']['evidence']],
        'accepted':c[0]['mechanism_utilization']['advisor_responses_accepted'],
        'deferred':[e['reason'] for e in c[1] if e['event']=='advisor_deferred'],
        'prompt_mentions_three_limit':'three' in ADVISOR_SYSTEM.lower() or '3' in ADVISOR_SYSTEM}
    assert results['advisor_four_visible_ids']['accepted']==0
    response['alternatives'][0]['evidence_ids']=['E1','E2','E3']
    c_valid=case.exercise(actions,[response])
    results['advisor_four_visible_ids']['three_ids_accepted']=c_valid[0]['mechanism_utilization']['advisor_responses_accepted']
    assert results['advisor_four_visible_ids']['three_ids_accepted']==1

    evidence={f'E{i}':{'after':'same'} for i in range(1,6)}
    memory={'conclusion':'Useful fact','condition':'For this file','evidence_ids':list(evidence)}
    try:
        Memories().admit(memory,evidence,set(evidence),lambda _: {})
    except ValueError as exc:
        results['memory_five_visible_ids']={'reason':str(exc),'all_ids_visible':True}
    memory['evidence_ids']=['E1','E2','E3']
    admitted,_=Memories().admit(memory,evidence,set(evidence),lambda _: {})
    results['memory_five_visible_ids']['three_ids_admitted']=admitted['id']

    wire=[]
    def fake_wire(self, **kwargs):
        wire.append(json.loads(kwargs['encoded']))
        return json.dumps({'choices':[{'message':{'content':'{"action":"submit","summary":"done"}'},
            'finish_reason':'stop'}],'usage':{'prompt_tokens':1,'completion_tokens':1}}).encode()
    client=OpenAICompatibleJSONClient(RetracModelConfig('offline','https://example.invalid','dummy-offline',
        provider='deepseek',request_attempts=1,parse_attempts=1))
    with patch.object(OpenAICompatibleJSONClient,'_request_bytes',fake_wire):
        client.complete_json(system_prompt=ACTION_SYSTEM,user_prompt='UNIQUE_EARLY_OBSERVATION')
        client.complete_json(system_prompt=ACTION_SYSTEM,user_prompt='CURRENT_PANEL_ONLY')
    results['conversation_wire']={'message_counts':[len(r['messages']) for r in wire],
        'second_request_contains_previous_turn':'UNIQUE_EARLY_OBSERVATION' in json.dumps(wire[1]),
        'roles_second_request':[m['role'] for m in wire[1]['messages']]}
    assert not results['conversation_wire']['second_request_contains_previous_turn']

    spec=importlib.util.spec_from_file_location('hai_outcomes',ROOT/'experiment_records/lhtb-hai12-hai082-20260929/outcomes.py')
    module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)
    official={'process_exit_code':0,'verifier_result':{'rewards':{'reward':0}},'exception_info':None}
    ending={'event':'method_end','result':{'stop_reason':'wall_budget'}}
    original=[{'event':'model_error'},ending]
    with_metrics=[{'event':'model_error'},{'event':'mechanism_utilization'},ending]
    infrastructure=[{'event':'method_end','result':{'stop_reason':'infrastructure_error'}}]
    results['outcome_classifier']={'deadline_adjacent':module.classify(official,original),
        'deadline_with_metrics':module.classify(official,with_metrics),
        'infrastructure_stop':module.classify(official,infrastructure)}
    assert results['outcome_classifier']['deadline_adjacent']['infrastructure_ok']
    assert not results['outcome_classifier']['deadline_with_metrics']['infrastructure_ok']
    assert results['outcome_classifier']['infrastructure_stop']['infrastructure_ok']
finally:
    case.doCleanups()
print(json.dumps(results,ensure_ascii=False,indent=2))
