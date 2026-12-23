"""Flag incidental branch evidence in the model's first read. No inference."""
import json,re
from pathlib import Path
from build import CASES
from adapter import HERE

def read_hits(step):
    action=step['action'].split()
    result=set()
    for line in step['output'].splitlines():
        m=re.match(r'^(?:(.*?\.py):)?(\d+):(.*)$',line)
        if not m or not m[3].strip():continue
        path=m[1] or (action[1].strip("'\"") if len(action)>1 and action[0]=='read' else '')
        path=path.removeprefix('/testbed/').removeprefix('/app/').removeprefix('./')
        if path:result.add((path,int(m[2])))
    return result

def audit(doc):
    (case,),arm=([v for v in CASES if v[0] in doc['task']],doc['paths'])
    shared=arm['early'][:doc['model_steps']]
    initial=set().union(*(read_hits(step) for step in shared))
    for stage,op in zip(['stable','changed'],case[-1][1:]):
        step=arm[stage][-1]
        if step['action']!=op[0] or op[1] not in step['output']:raise ValueError('probe changed')
        path=op[0].split()[1]
        target=read_hits(step)
        needed={(path,int(line.split(':',1)[0])) for line in step['output'].splitlines() if op[1] in line}
        yield dict(task=doc['task'],stage=stage,shared_lines=len(initial&target),probe_lines=len(target),
                   anchor_lines_seen=sorted(initial&needed),literal_seen=any(op[1] in t['output'] for t in shared))

if __name__=='__main__':
    for p in sorted((HERE.parent/'traces').glob('swe-*/verified.json')):
        for result in audit(json.loads(p.read_bytes())):
            print(json.dumps(result,sort_keys=True))
