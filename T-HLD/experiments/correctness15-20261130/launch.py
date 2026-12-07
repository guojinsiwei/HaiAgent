from pathlib import Path
import base64,json,subprocess
code=r'''
from pathlib import Path
import hashlib,json,os,socket,subprocess,sys,time
r=Path('/mnt/data3/surf3/t-hld-correctness15-20261130');p=json.loads((r/'ready.json').read_text())
assert socket.gethostname()=='l20-G8600-V7'
for n,h in p['deployment_sha256'].items():assert hashlib.sha256((r/n).read_bytes()).hexdigest()==h
assert p['total_tasks']==15 and p['concurrency']==5
data=sys.stdin.buffer.read();assert json.loads(data)['key']
with (r/'launch.json').open('x') as receipt,(r/'campaign.log').open('x') as log:
 c=subprocess.Popen([str(r/'venv/bin/python'),str(r/'coordinator.py')],cwd=r,stdin=subprocess.PIPE,stdout=log,stderr=log,start_new_session=True)
 c.stdin.write(data);c.stdin.close()
 record=dict(pid=c.pid,start_ticks=(Path('/proc')/str(c.pid)/'stat').read_text().split()[21],time=time.time(),tasks=15,concurrency=5)
 json.dump(record,receipt);receipt.flush();os.fsync(receipt.fileno());print(json.dumps(record))
'''
cmd='python3 -c "import base64;exec(base64.b64decode(\''+base64.b64encode(code.encode()).decode()+'\'))"'
payload={'key':Path('.runtime-secrets/taotoken-evolution-20261123.key').read_text().strip()}
r=subprocess.run(['ssh','-T','-o','BatchMode=yes','surf3-new',cmd],input=json.dumps(payload),text=True,capture_output=True,timeout=60)
print(r.stdout);print(r.stderr);raise SystemExit(r.returncode)
