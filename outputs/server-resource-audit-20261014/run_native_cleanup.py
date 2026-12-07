import base64
import json
from pathlib import Path
import subprocess
import sys

ROOT=Path(__file__).resolve().parent
a=json.loads((ROOT/'A-owned-snapshot-candidates.json').read_text(encoding='utf-8'))
images=json.loads((ROOT/'images.json').read_text(encoding='utf-8-sig'))['images']
by_id={r['Id']:r for r in images}
events=[json.loads(line) for line in (ROOT/'cleanup-20261014-210633.jsonl').read_text(encoding='utf-8').splitlines()]
baseline=next(r for r in events if r['kind']=='preflight_complete')
payload=dict(baseline=baseline,images=[dict(id=r['id'],tag=r['tags'][0],native_ref='docker.io/library/'+r['tags'][0],
    descriptor_digest=by_id[r['id']]['Descriptor']['digest'],owner=r['owner'],ownership_record=r['ownership_record']) for r in a['images']])
source=(ROOT/'native_cleanup_remote.py').read_text(encoding='utf-8').replace('__DATA__',base64.b64encode(json.dumps(payload).encode()).decode())
p=subprocess.Popen(['ssh','-o','BatchMode=yes','-o','ConnectTimeout=12','-o','ServerAliveInterval=20','-o','ServerAliveCountMax=6',
    '-i','C:/Users/54177/.ssh/cubestudio_notebook','lizh639@172.16.108.236','python3','-'],stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.PIPE)
p.stdin.write(source.encode());p.stdin.close()
with (ROOT/'native-cleanup.jsonl').open('w',encoding='utf-8') as log:
    for raw in p.stdout:
        line=raw.decode(errors='replace');log.write(line);log.flush();d=json.loads(line)
        display={k:v for k,v in d.items() if k not in ('references','result_lines','remaining_approved_refs','lost_protected_refs')}
        for key in ('remaining_approved_refs','lost_protected_refs'):
            if key in d:display[key]=len(d[key])
        print(json.dumps(display),flush=True)
        if d['kind']=='final':(ROOT/'cleanup-final.json').write_text(json.dumps(d,ensure_ascii=False,indent=2),encoding='utf-8')
stderr=p.stderr.read().decode(errors='replace');code=p.wait()
if stderr:print(stderr[-5000:],file=sys.stderr,flush=True)
print(json.dumps(dict(kind='native_local_exit',exit_code=code)),flush=True)
raise SystemExit(code)
