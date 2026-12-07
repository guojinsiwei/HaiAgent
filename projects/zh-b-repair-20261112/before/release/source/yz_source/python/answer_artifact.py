"""Extract only the proposed deliverable, never Solver completion commentary."""
import json

TASK_TYPES = ('RETRIEVE', 'NAVIGATE', 'MUTATE')
STATUSES = ('SUCCESS','UNKNOWN_ERROR','ACTION_NOT_ALLOWED_ERROR','PERMISSION_DENIED_ERROR',
            'NOT_FOUND_ERROR','DATA_VALIDATION_ERROR','FAILURE','FAIL','NOT_FOUND','INFEASIBLE')

UNIT_POLICY = '''Preserve the observed unit, currency, scale and precision when reporting a quantity.
For example, a size observed with an inch symbol must retain the inch unit in the answer
when the requested field format permits text. Never guess a unit or silently convert it.
If the task explicitly requires numeric fields, keep them numeric and follow its specified
unit convention; do not add unrequested keys or override an exact output schema.
Keep units attached to their corresponding values and objects, including in nested results.'''


def answer_protocol_hint():
    example = {'task_type':'RETRIEVE','status':'SUCCESS',
               'retrieved_data':['<replace with the actual observed answer, including its unit if any>'],'error_details':None}
    return ('Completion format: put FINAL_ANSWER_JSON: followed by one JSON object in the '
            'Thought section, OUTSIDE the python code block. Required keys: task_type, status, '
            'retrieved_data, error_details (null on success). task_type allowed values: '+json.dumps(TASK_TYPES)+
            '; status allowed values: '+json.dumps(('SUCCESS',))+
            '. Successful RETRIEVE requires a list in retrieved_data, including for prose advice; '
            'do not use task_type="answer" or "openqa". Choose task_type and status from the '
            'actual task and observations; this format example does not establish success. '
            'A retrieval format example (replace its placeholder, never copy it as evidence): '+
            json.dumps(example)+'. For NAVIGATE/MUTATE use retrieved_data=null unless the task '
            'explicitly requests returned information. Finish with ONE python fenced block '
            'containing computer.terminate(status="success"), '
            'with ONLY the status argument. Preserve the substantive answer and completed GUI work; '
            'repairing its wrapper does not justify repeating writes or claiming success.')


def solver_protocol_feedback(error, require_final_answer=False):
    return ('Action was NOT executed. Repair its format: '+str(error)+
            '. Use ## Thought: and ## Action: headings, one python fenced block, direct GUI '
            'calls with literals and full screenshot pixel coordinates. '
            'Attribute assignments such as pyautogui.PAUSE = 0.5 are unsupported; '
            'use explicit bounded pyautogui.sleep(...) calls to express required waits. '
            'Never invent observations or call screenshot; the environment provides images. '+
            (answer_protocol_hint() if require_final_answer or 'FINAL_ANSWER_JSON' in str(error) else
             'For successful termination use computer.terminate(status="success") with ONLY status. Voluntary abandonment is forbidden; unfinished tasks must continue with GUI actions or recovery.'))

def proposed_answer(raw):
    marker='FINAL_ANSWER_JSON:'
    if marker not in raw:return None
    if raw.count(marker)!=1:raise ValueError('Exactly one FINAL_ANSWER_JSON deliverable is required')
    value,_=json.JSONDecoder().raw_decode(raw.rsplit(marker,1)[1].lstrip())
    if not isinstance(value,dict) or value.get('task_type') not in TASK_TYPES:
        raise ValueError('FINAL_ANSWER_JSON requires a supported task_type; allowed='+json.dumps(TASK_TYPES))
    if value.get('status') not in STATUSES:
        raise ValueError('FINAL_ANSWER_JSON has invalid status; allowed='+json.dumps(STATUSES))
    if 'retrieved_data' not in value:raise ValueError('FINAL_ANSWER_JSON missing retrieved_data')
    if value['task_type']=='RETRIEVE' and value['status']=='SUCCESS' and not isinstance(value['retrieved_data'],list):
        raise ValueError('Successful retrieval requires a list of answer values')
    if len(json.dumps(value))>20000:raise ValueError('FINAL_ANSWER_JSON too long')
    return {k:value[k] for k in ('task_type','status','retrieved_data')}
