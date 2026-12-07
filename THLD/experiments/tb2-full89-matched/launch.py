from pathlib import Path
import subprocess, sys, json, base64
R='/mnt/sdb/home/lizh639/thld-tb2-full89-matched-20261126'
offline='--preflight' in sys.argv
code='''import subprocess,sys,json,os,hashlib
from pathlib import Path
r=Path(%r)
offline=%r
assert (r/'ready.json').exists()
assert (r/'VERIFIED.json').exists()
assert hashlib.sha256((r/'ready.json').read_bytes()).hexdigest()==json.loads((r/'VERIFIED.json').read_text())['ready_sha256']
marker=r/('preflight-02-launch.json' if offline else 'launch.json')
with marker.open('x') as receipt:
 payload=sys.stdin.buffer.read()
 args=['/mnt/sdb/home/lizh639/tb2-hld-v9-failed8-20261022/venv/bin/python',str(r/'coordinator.py')]+(['--preflight'] if offline else [])
 with (r/('preflight-02-campaign.log' if offline else 'campaign.log')).open('x') as log:
  p=subprocess.Popen(args,cwd=r,stdin=subprocess.PIPE,stdout=log,stderr=log,start_new_session=True)
  p.stdin.write(payload);p.stdin.close()
 json.dump(dict(pid=p.pid,offline=offline),receipt)
 print(json.dumps(dict(pid=p.pid,offline=offline)))
'''%(R,offline)
payload={} if offline else dict(key=Path('.runtime-secrets/taotoken-evolution-20261123.key').read_text().strip())
encoded=base64.b64encode(code.encode()).decode()
command='python3 -c '+"\"import base64;exec(base64.b64decode('"+encoded+"'))\""
out=subprocess.run(['ssh','-o','ConnectTimeout=15','-i','C:/Users/54177/.ssh/cubestudio_notebook','-o','BatchMode=yes','lizh639@172.16.108.236',command],input=json.dumps(payload),text=True,capture_output=True,timeout=60)
print(out.stdout);print(out.stderr);sys.exit(out.returncode)

