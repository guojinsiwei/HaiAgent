"""Read-only counts of applied roles and semantic records; no prompts or answers."""
import collections,json
from pathlib import Path
R=Path(__file__).resolve().parent
out=[]
for p in (R/'environments').glob('*/runs/**/controller.json'):
    if 'runtime' in p.relative_to(R).parts:continue
    try:s=json.loads(p.read_text())
    except (OSError,ValueError):continue
    roles=collections.Counter(e.get('role') for e in s.get('events',[]) if e.get('type')=='role_applied')
    out.append(dict(path=str(p.relative_to(R)),roles_applied=dict(roles),actions=sum(e.get('type')=='action_dispatched' for e in s.get('events',[])),
        semantic_records=len(s.get('semanticTrace',{}).get('records',[])),role_errors=s.get('roleErrors',[]),active_role_errors=s.get('activeRoleErrors',{}),halted=s.get('halted')))
print(json.dumps(out,indent=2))
