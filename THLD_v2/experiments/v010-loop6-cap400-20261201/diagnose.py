"""Read-only collection of terminal error receipts from the completed pilot."""
import base64
import json
import subprocess

remote = r'''
from pathlib import Path
import json
root=Path('/mnt/data3/surf3/thld-v2-loop6-cap400-20261201')
rows=[]
for state_file in sorted((root/'state').glob('*.json')):
    state=json.loads(state_file.read_text());task=state_file.stem
    dirs=list((root/'jobs'/f'thld-v2-{task}').glob('*/agent/thld-v2'))
    row={'task':task,'state':state}
    if dirs:
        directory=dirs[0]
        result=directory/'result.json'
        if result.exists():
            value=json.loads(result.read_text());row['result']={key:value.get(key) for key in ['status','stopReason','error','cleanupErrors','usage']}
        events=directory/'events.jsonl'
        if events.exists():
            parsed=[]
            for line in events.read_text().splitlines():
                try:parsed.append(json.loads(line))
                except json.JSONDecodeError:pass
            row['tail']=parsed[-8:]
        transport=directory.parent/'transport-output.txt'
        if transport.exists():row['transport_tail']=transport.read_text(errors='replace')[-2000:]
    rows.append(row)
print(json.dumps(rows))
'''
command = "python3 -c \"import base64;exec(base64.b64decode('" + base64.b64encode(remote.encode()).decode() + "'))\""
result = subprocess.run(["ssh", "-T", "-o", "BatchMode=yes", "surf3-new", command], capture_output=True, text=True, timeout=60)
if result.returncode:
    raise RuntimeError(result.stderr[-1500:])
print(result.stdout)
