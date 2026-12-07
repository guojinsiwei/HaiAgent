import base64
import json
from pathlib import Path
import subprocess
import sys

root = Path(__file__).resolve().parent
manifest = json.loads((root/'B-other-image-candidates.json').read_text(encoding='utf-8'))
payload = {'groups': manifest['groups']}
source = (root/'delete_B_remote.py').read_text(encoding='utf-8').replace(
    '__DATA__', base64.b64encode(json.dumps(payload).encode()).decode())
cmd = ['ssh', '-o', 'BatchMode=yes', '-o', 'ConnectTimeout=12',
       '-o', 'ServerAliveInterval=20', '-o', 'ServerAliveCountMax=6',
       '-i', 'C:/Users/54177/.ssh/cubestudio_notebook',
       'lizh639@172.16.108.236', 'python3', '-']
proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
proc.stdin.write(source.encode())
proc.stdin.close()
with (root/'B-cleanup.jsonl').open('w', encoding='utf-8') as log:
    for raw in proc.stdout:
        line = raw.decode(errors='replace')
        log.write(line)
        log.flush()
        event = json.loads(line)
        display = {k:v for k,v in event.items() if k not in ('refs','result_lines','disk','before','after','container_ids','container_ids_after')}
        for key in ('remaining','remaining_refs','lost_protected','unexpected','absent_refs','missing','changed','in_use'):
            if key in display:
                display[key] = len(display[key])
        print(json.dumps(display), flush=True)
        if event['kind'] == 'final':
            (root/'B-cleanup-final.json').write_text(json.dumps(event, ensure_ascii=False, indent=2), encoding='utf-8')
stderr = proc.stderr.read().decode(errors='replace')
code = proc.wait()
if stderr:
    print(stderr[-5000:], file=sys.stderr, flush=True)
print(json.dumps(dict(kind='local_exit', exit_code=code)), flush=True)
raise SystemExit(code)
