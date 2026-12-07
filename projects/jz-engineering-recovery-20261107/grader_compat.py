"""Repair judge formatting only; preserve the official grading question/rule."""
from copy import deepcopy

def grade(client,messages):
    prompt=' '.join(str(m.get('content','')) for m in messages)
    tokens=('partially correct','incorrect','correct') if 'partially correct' in prompt else ('different','same') if "'different'" in prompt else None
    if tokens is None:return client.complete('grader',messages)
    current=deepcopy(messages)
    for attempt in range(3):
        answer=client.complete('grader',current)
        if isinstance(answer,str) and any(t in answer.lower() for t in tokens):return answer
        if attempt==2:raise ValueError('official grader output protocol invalid after two formatting repairs')
        current.extend([{'role':'assistant','content':str(answer)},
                        {'role':'user','content':'Your response did not satisfy the official output format. '
                         'Keep the original question, reference and student answer unchanged. '
                         'Return exactly one of: '+', '.join(tokens)+'. Do not return N/A or add commentary.'}])
