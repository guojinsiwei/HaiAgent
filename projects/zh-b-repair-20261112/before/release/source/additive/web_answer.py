"""Validate the public WebArena answer contract before terminating an episode."""
import json


def validate_answer(value):
    if not isinstance(value, str):
        raise ValueError('Web done.answer must be a JSON-encoded object string')
    answer = json.loads(value)
    if not isinstance(answer, dict):
        raise ValueError('Web answer must contain a task result object, not a bare list')
    if set(answer) != {'task_type', 'status', 'retrieved_data', 'error_details'}:
        raise ValueError('Web answer requires task_type,status,retrieved_data,error_details')
    if answer['task_type'] not in ('RETRIEVE', 'MUTATE', 'NAVIGATE'):
        raise ValueError('Unknown Web task_type')
    if answer['status'] != 'SUCCESS' or answer['error_details'] is not None:
        raise ValueError('Unfinished tasks must continue GUI interaction; abandonment is forbidden')
    data = answer['retrieved_data']
    if answer['task_type'] == 'RETRIEVE':
        if not isinstance(data, list):
            raise ValueError('RETRIEVE requires a list of observed results')
    elif data is not None:
        raise ValueError('MUTATE/NAVIGATE require retrieved_data null')
    return answer
