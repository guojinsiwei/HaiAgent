import base64
import json
from pathlib import Path
import subprocess
import sys

root = Path(__file__).resolve().parent
inventory = json.loads((root/'post-personal-cleanup-images.json').read_text(encoding='utf-8-sig'))['images']
usage = {r['Id']:r for r in json.loads((root/'remaining-df-images.json').read_text(encoding='utf-8-sig'))['df']['Images']}
source_plan = Path('experiment_records/lhtb-full-v161-20260926/task-resources.json').read_text(encoding='utf-8')
names = ('zli12321/lhtb-su2-airfoil-regression:20260615',
         'zli12321/lhtb-spice-ephemeris-regression:20260615')
assert all(name in source_plan for name in names)
selected = [r for r in inventory if any(t in names for t in r.get('RepoTags') or [])]
assert len(selected) == 2
payload = {'images':[dict(id=r['Id'], tags=r['RepoTags'], digests=r.get('RepoDigests') or [],
                          descriptor=r['Descriptor'], container_references=r['Containers'],
                          evidence=['experiment_records/lhtb-full-v161-20260926/task-resources.json'],
                          size_bytes=usage[r['Id']]['Size'],
                          shared_size_bytes=usage[r['Id']]['SharedSize']) for r in selected]}
(root/'LHTB-final2-approved-images.json').write_text(json.dumps(payload,ensure_ascii=False,indent=2),encoding='utf-8')
source = (root/'delete_lhtb2_remote.py').read_text(encoding='utf-8').replace(
    '__DATA__', base64.b64encode(json.dumps(payload).encode()).decode())
cmd = ['ssh','-o','BatchMode=yes','-o','ConnectTimeout=12',
       '-o','ServerAliveInterval=20','-o','ServerAliveCountMax=6',
       '-i','C:/Users/54177/.ssh/cubestudio_notebook',
       'lizh639@172.16.108.236','python3','-']
proc = subprocess.Popen(cmd,stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.PIPE)
proc.stdin.write(source.encode())
proc.stdin.close()
with (root/'LHTB-final2-cleanup.jsonl').open('w',encoding='utf-8') as log:
    for raw in proc.stdout:
        line = raw.decode(errors='replace')
        log.write(line)
        log.flush()
        event = json.loads(line)
        display = {k:v for k,v in event.items() if k not in ('refs','result_lines','disk','before','after','container_ids','container_ids_after')}
        for key in ('remaining','remaining_refs','lost_protected','unexpected','absent_refs','missing','changed','in_use'):
            if key in display:
                display[key] = len(display[key])
        print(json.dumps(display),flush=True)
        if event['kind'] == 'final':
            (root/'LHTB-final2-cleanup-final.json').write_text(json.dumps(event,ensure_ascii=False,indent=2),encoding='utf-8')
stderr = proc.stderr.read().decode(errors='replace')
code = proc.wait()
if stderr:
    print(stderr[-5000:],file=sys.stderr,flush=True)
print(json.dumps(dict(kind='local_exit',exit_code=code)),flush=True)
raise SystemExit(code)
