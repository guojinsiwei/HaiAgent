"""Read-only error receipt collector for the 0.1.1 rerun."""
import base64
import json
import subprocess

remote = r'''
from pathlib import Path
import json
root=Path('/mnt/data3/surf3/thld-v2-v011-loop6-cap400-20261201');rows=[]
for state_file in sorted((root/'state').glob('*.json')):
    task=state_file.stem;dirs=list((root/'jobs'/f'thld-v2-{task}').glob('*/agent/thld-v2'));row={'task':task}
    if dirs:
        directory=dirs[0];result=directory/'result.json';session=list((directory/'sessions').glob('**/session.v4.jsonl'))
        if result.exists():
            value=json.loads(result.read_text());row['result']={key:value.get(key) for key in ['status','stopReason','error','errorCode','usage']}
        if session:row['session_tail']=session[0].read_text(errors='replace').splitlines()[-4:]
        events=directory/'events.jsonl'
        if events.exists():row['events_tail']=events.read_text(errors='replace').splitlines()[-8:]
    rows.append(row)
print(json.dumps(rows))
'''
command="python3 -c \"import base64;exec(base64.b64decode('"+base64.b64encode(remote.encode()).decode()+"'))\""
result=subprocess.run(['ssh','-T','-o','BatchMode=yes','surf3-new',command],capture_output=True,text=True,timeout=60)
if result.returncode:raise RuntimeError(result.stderr[-1500:])
print(result.stdout)
