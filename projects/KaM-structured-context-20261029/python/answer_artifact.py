"""Extract only the proposed deliverable, never Solver completion commentary."""
import json

def proposed_answer(raw):
    marker='FINAL_ANSWER_JSON:'
    if marker not in raw:return None
    value,_=json.JSONDecoder().raw_decode(raw.rsplit(marker,1)[1].lstrip())
    if not isinstance(value,dict) or value.get('task_type') not in {'RETRIEVE','NAVIGATE','MUTATE'}:
        raise ValueError('FINAL_ANSWER_JSON requires a supported task_type')
    if value.get('status') not in {'SUCCESS','UNKNOWN_ERROR','ACTION_NOT_ALLOWED_ERROR','PERMISSION_DENIED_ERROR','NOT_FOUND_ERROR','DATA_VALIDATION_ERROR','FAILURE','FAIL','NOT_FOUND','INFEASIBLE'}:
        raise ValueError('FINAL_ANSWER_JSON has invalid status')
    if 'retrieved_data' not in value:raise ValueError('FINAL_ANSWER_JSON missing retrieved_data')
    if value['task_type']=='RETRIEVE' and value['status']=='SUCCESS' and not isinstance(value['retrieved_data'],list):
        raise ValueError('Successful retrieval requires a list of answer values')
    if len(json.dumps(value))>20000:raise ValueError('FINAL_ANSWER_JSON too long')
    return {k:value[k] for k in ('task_type','status','retrieved_data')}
