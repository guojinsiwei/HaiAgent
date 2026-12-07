"""Read-only inventory of recurring cooperation failures in archived real trajectories."""
from pathlib import Path
import collections
import hashlib
import json
import re

root=Path(__file__).resolve().parent
source=root.parent/'yz-log-review-20261030/snapshot/attempts'
patterns={
    'citation':r'unknown.*(?:evidence|observation|citation)|(?:evidence|observation|citation).*(?:unknown|missing|supplied)|reference.*(?:unknown|missing)',
    'partition':r'partition|chronological|segment.*(?:batch|exactly|transition)',
    'gui_protocol':r'invalid GUI object',
    'stale_observation':r'stale|current frame|current observation',
}
rows=[]
for path in sorted(source.rglob('controller.json')):
    data=json.loads(path.read_bytes())
    hits=[]
    for index,event in enumerate(data.get('events',[])):
        if event.get('type') not in ['role_unavailable','role_rejected','completion_review','critic_released']:
            continue
        text=str(event.get('reason',''))
        categories=[name for name,pattern in patterns.items() if re.search(pattern,text,re.I)]
        if categories:
            hits.append({'event_index':index,'step':event.get('step'),'type':event.get('type'),
                         'role':event.get('role'),'reason':text,'categories':categories})
    errors=[]
    for event in data.get('roleErrors',[]):
        text=str(event.get('reason',''))
        categories=[name for name,pattern in patterns.items() if re.search(pattern,text,re.I)]
        if categories:errors.append({'role':event.get('role'),'step':event.get('step'),'reason':text,'categories':categories})
    rows.append({'path':str(path.relative_to(root.parent)),
                 'sha256':hashlib.sha256(path.read_bytes()).hexdigest(),'task_id':data.get('taskId'),
                 'instruction':data.get('instruction'),'halted':data.get('halted'),'steps':data.get('step'),
                 'event_hits':hits,'role_errors':errors})
summary={'controllers':len(rows),'unique_tasks':len({x['task_id'] for x in rows}),
         'tasks_by_category':{name:sorted({str(row['task_id']) for row in rows if any(name in e['categories'] for e in row['event_hits']+row['role_errors'])}) for name in patterns}}
result={'summary':summary,'rows':rows,'model_calls':0,'gui_actions':0,
        'scope':'Historical outcome inventory only. Final snapshots cannot substitute for frozen pre-call controller state.'}
(root/'trajectory-inventory.json').write_text(json.dumps(result,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
print(json.dumps(summary,ensure_ascii=False,indent=2))
