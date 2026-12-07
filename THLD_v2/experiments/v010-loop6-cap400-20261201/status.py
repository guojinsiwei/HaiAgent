"""Read-only THLD v2 pilot status; this script never starts or restarts work."""
from pathlib import Path
import base64
import json
import subprocess
import sys

ROOT = Path(__file__).resolve().parent
remote = r'''
from pathlib import Path
import json
root=Path('/mnt/data3/surf3/thld-v2-loop6-cap400-20261201')
launch=json.loads((root/'launch.json').read_text())
proc=Path('/proc')/str(launch['pid'])
alive=proc.exists() and (proc/'stat').read_text().split()[21]==launch['start_ticks']
rows=[]
for spec in json.loads((root/'ready.json').read_text())['tasks']:
    task=spec['task']; state_path=root/'state'/f'{task}.json'
    state=json.loads(state_path.read_text()) if state_path.exists() else {'phase':'pending'}
    row={'task':task,'phase':state.get('phase'),'reward':state.get('reward'),'failure':state.get('engineering_failure'),'requests':0,'tools':0,'tokens':0,'unknown':0,'status':None}
    dirs=list((root/'jobs'/f'thld-v2-{task}').glob('*/agent/thld-v2'))
    if dirs:
        directory=dirs[0]
        result=directory/'result.json'
        events=directory/'events.jsonl'
        if events.exists():
            for line in events.read_text().splitlines():
                try: event=json.loads(line)
                except json.JSONDecodeError: continue
                if event.get('event')=='request_settled':
                    row['requests']+=1;row['tokens']+=event.get('tokens',0);row['unknown']+=event.get('status')=='unknown'
                elif event.get('event')=='experiment_admitted':row['tools']+=1
        if result.exists():
            value=json.loads(result.read_text());row['status']=value.get('status')
            usage=value.get('usage',{});row.update(requests=usage.get('requests',row['requests']),tools=usage.get('tools',row['tools']),tokens=usage.get('tokens',row['tokens']),unknown=usage.get('unknown',row['unknown']))
    rows.append(row)
progress=json.loads((root/'progress.json').read_text()) if (root/'progress.json').exists() else None
print(json.dumps({'coordinator_alive':alive,'progress':progress,'rows':rows}))
'''
command = "python3 -c \"import base64;exec(base64.b64decode('" + base64.b64encode(remote.encode()).decode() + "'))\""
result = subprocess.run(["ssh", "-T", "-o", "BatchMode=yes", "surf3-new", command], capture_output=True, text=True, timeout=60)
if result.returncode:
    raise RuntimeError(result.stderr[-1500:])
data = json.loads(result.stdout)
(ROOT / "LAST-STATUS.json").write_text(json.dumps(data, indent=2))
if "--compact" in sys.argv:
    print(json.dumps({"coordinator_alive": data["coordinator_alive"], "active": data["progress"]["active"] if data["progress"] else [], "pending": data["progress"]["pending"] if data["progress"] else [], "rows": data["rows"]}, ensure_ascii=False))
else:
    print(json.dumps(data, ensure_ascii=False))
