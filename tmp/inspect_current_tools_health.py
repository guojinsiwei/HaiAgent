import json,time
from pathlib import Path
root=Path('/var/tmp/longcli-dh-tools-execution-repair3-20261008')
def read(p):return json.loads(p.read_text()) if p.exists() else {}
h=read(root/'health.json');g=read(root/'grading-health.json')
rows=[]
for d in (root/'jobs').iterdir():
 s=read(d/'summary.json')
 if s:rows.append({k:s.get(k) for k in ('task','state','stop_reason','task_local_error','engineering_fault','tool_calls','actual_api_attempts')})
print(json.dumps({'health':h,'grading':g,'completed_tasks':rows,
 'mail':{k:v for k,v in read(root/'notification-health.json').items() if k in ('state','updated','pid','recipient','model_calls')},
 'time':time.time()}))
