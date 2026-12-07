"""Export only recorded planner replies for offline regression; no requests replayed."""
import base64, json, subprocess
from pathlib import Path
code = """
from pathlib import Path
import json
root=Path('/mnt/data3/surf3/thld-v2-v011-loop6-cap400-20261201/jobs')
rows=[]
for path in sorted(root.glob('*/*/agent/thld-v2/events.jsonl')):
 for line in path.read_text().splitlines():
  row=json.loads(line)
  if row.get('event')=='role' and row.get('role')=='planner':
   rows.append({'task':path.parts[-5],'originalTask':row['payload']['originalTask'],'reply':row['value']})
print(json.dumps(rows))
"""
cmd="python3 -c \"import base64;exec(base64.b64decode('"+base64.b64encode(code.encode()).decode()+"'))\""
r=subprocess.run(['ssh','-T','-o','BatchMode=yes','surf3-new',cmd],capture_output=True,text=True,timeout=60)
r.check_returncode();rows=json.loads(r.stdout);assert len(rows)==6
path=Path(__file__).resolve().parents[1]/'tests/fixtures/planner-v011.json'
path.parent.mkdir(exist_ok=True);path.write_text(json.dumps(rows,indent=2),encoding='utf-8')
print(json.dumps({'exported':len(rows),'model_calls':0}))
