"""Launch one fresh paired decision analysis; does not dispatch benchmark tasks."""
from pathlib import Path
import base64,json,subprocess
R=Path(__file__).resolve().parent
assert json.loads((R/'LIVE-REPLAY-READY.json').read_text())['model_requests_planned']==12
code=r'''
from pathlib import Path
import hashlib,json,os,socket,subprocess,sys
r=Path('/mnt/data3/surf3/t-hld-loop-replay-20261201');assert socket.gethostname()=='l20-G8600-V7'
for name,h in json.loads((r/'manifest.json').read_text()).items():assert hashlib.sha256((r/name).read_bytes()).hexdigest()==h
assert not (r/'live').exists() and not (r/'LAUNCH.json').exists()
payload=sys.stdin.buffer.read();assert json.loads(payload)['key']
node='/mnt/data3/surf3/t-hld-correctness15-20261130/offline-runtime/node/bin/node'
argv=[node,str(r/'replay-continuation.mjs'),'--input',str(r/'snapshots'),'--out',str(r/'live'),'--runtime','/mnt/data3/surf3/t-hld-repair051-20261201/T-HLD']
(r/'LAUNCH.json').open('x').write(json.dumps(dict(purpose='first proposed decisions only',benchmark_resumed=False,planned_model_calls=12)))
p=subprocess.run(argv,input=payload,cwd=r)
raise SystemExit(p.returncode)
'''
cmd='python3 -c "import base64;exec(base64.b64decode(\''+base64.b64encode(code.encode()).decode()+'\'))"'
key=(R.parents[2]/'.runtime-secrets/taotoken-evolution-20261123.key').read_text().strip()
p=subprocess.Popen(['ssh','-T','-o','BatchMode=yes','surf3-new',cmd],stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True)
p.stdin.write(json.dumps({'key':key}));p.stdin.close()
for line in p.stdout:print(line,end='',flush=True)
error=p.stderr.read();p.wait()
if error:print(error.replace(key,'[redacted]')[-3000:])
raise SystemExit(p.returncode)
