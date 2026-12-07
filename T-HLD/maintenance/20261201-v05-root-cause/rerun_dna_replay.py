"""One paired DNA decision check after the replay-discovered repair."""
from pathlib import Path
import base64,hashlib,io,json,subprocess,zipfile
R=Path(__file__).resolve().parent;P=R.parents[1]
q=P/'verification/loop-replay-dna-repair-20261201'
files={'replay-continuation.mjs':(P/'scripts/replay-continuation.mjs').read_bytes()}
for mode in ['recovery-enabled','recovery-disabled']:
 name=f'snapshots/dna-assembly/{mode}/request-at-loop.json';files[name]=(q/'dna-assembly'/mode/'request-at-loop.json').read_bytes()
files['source-proof.json']=(q/'report.json').read_bytes()
b=io.BytesIO()
with zipfile.ZipFile(b,'w',compression=zipfile.ZIP_DEFLATED) as z:
 for name,data in files.items():z.writestr(name,data)
package=b.getvalue();digest=hashlib.sha256(package).hexdigest()
code=r'''
from pathlib import Path
import hashlib,io,json,sys,zipfile
r=Path('/mnt/data3/surf3/t-hld-loop-replay-20261201/dna-repair');r.mkdir()
data=sys.stdin.buffer.read();assert hashlib.sha256(data).hexdigest()==EXPECTED
with zipfile.ZipFile(io.BytesIO(data)) as z:
 for name in z.namelist():assert not Path(name).is_absolute() and '..' not in Path(name).parts
 z.extractall(r)
prior=json.loads((r.parent/'live/report.json').read_text());assert prior['paidRequests']==12 and prior['unknown']==0 and not prior['blocked']
budget=8000000-prior['accountedMicroCny'];assert budget>0
(r/'READY.json').write_text(json.dumps(dict(purpose='Two paired DNA first decisions after wrapper/recovery repair',prior_microcny=prior['accountedMicroCny'],remaining_microcny=budget,queue_created=False,package_sha256=EXPECTED)))
print(json.dumps(dict(staged=True,remaining_microcny=budget)))
'''
def cmd(source):return 'python3 -c "import base64;exec(base64.b64decode(\''+base64.b64encode(source.encode()).decode()+'\'))"'
p=subprocess.run(['ssh','-T','-o','BatchMode=yes','surf3-new',cmd('EXPECTED='+repr(digest)+'\n'+code)],input=package,capture_output=True,timeout=60)
if p.returncode:raise RuntimeError(p.stderr.decode(errors='replace')[-1500:])
print(p.stdout.decode(),flush=True)
launch=r'''
from pathlib import Path
import json,subprocess,sys
r=Path('/mnt/data3/surf3/t-hld-loop-replay-20261201/dna-repair');assert not (r/'live').exists()
budget=json.loads((r/'READY.json').read_text())['remaining_microcny']
payload=sys.stdin.buffer.read();assert json.loads(payload)['key']
node='/mnt/data3/surf3/t-hld-correctness15-20261130/offline-runtime/node/bin/node'
argv=[node,str(r/'replay-continuation.mjs'),'--input',str(r/'snapshots'),'--out',str(r/'live'),'--runtime','/mnt/data3/surf3/t-hld-repair051-20261201/T-HLD','--budget-microcny',str(budget)]
p=subprocess.run(argv,input=payload,cwd=r);raise SystemExit(p.returncode)
'''
key=(R.parents[2]/'.runtime-secrets/taotoken-evolution-20261123.key').read_text().strip()
p=subprocess.Popen(['ssh','-T','-o','BatchMode=yes','surf3-new',cmd(launch)],stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True)
p.stdin.write(json.dumps({'key':key}));p.stdin.close()
for line in p.stdout:print(line,end='',flush=True)
error=p.stderr.read();p.wait()
if error:print(error.replace(key,'[redacted]')[-3000:])
raise SystemExit(p.returncode)
