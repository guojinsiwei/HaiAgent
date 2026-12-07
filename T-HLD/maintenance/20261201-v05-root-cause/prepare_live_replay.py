"""Stage paired read-only decision inputs. No model call in this script."""
from pathlib import Path
import base64,hashlib,io,json,subprocess,zipfile
R=Path(__file__).resolve().parent;P=R.parents[1];Q=P/'verification/loop-replay-full-20261201'
tasks=['portfolio-optimization','regex-chess','dna-assembly','tune-mjcf','largest-eigenval','model-extraction-relu-logits']
files={'replay-continuation.mjs':(P/'scripts/replay-continuation.mjs').read_bytes()}
for task in tasks:
 for mode in ['recovery-enabled','recovery-disabled']:
  path=Path('snapshots')/task/mode/'request-at-loop.json';files[path.as_posix()]=(Q/task/mode/'request-at-loop.json').read_bytes()
manifest={name:hashlib.sha256(data).hexdigest() for name,data in files.items()}
b=io.BytesIO()
with zipfile.ZipFile(b,'w',compression=zipfile.ZIP_DEFLATED) as z:
 for name,data in files.items():z.writestr(name,data)
 z.writestr('manifest.json',json.dumps(manifest))
data=b.getvalue();digest=hashlib.sha256(data).hexdigest()
code=r'''
from pathlib import Path
import hashlib,io,json,socket,sys,zipfile
assert socket.gethostname()=='l20-G8600-V7'
data=sys.stdin.buffer.read();assert hashlib.sha256(data).hexdigest()==EXPECTED
r=Path('/mnt/data3/surf3/t-hld-loop-replay-20261201');r.mkdir()
with zipfile.ZipFile(io.BytesIO(data)) as z:
 for name in z.namelist():assert not Path(name).is_absolute() and '..' not in Path(name).parts
 z.extractall(r)
m=json.loads((r/'manifest.json').read_text())
for name,h in m.items():assert hashlib.sha256((r/name).read_bytes()).hexdigest()==h
runtime=Path('/mnt/data3/surf3/t-hld-repair051-20261201');p=json.loads((runtime/'REPAIR-READY.json').read_text())
assert (runtime/'USER-STOP').exists() and p['linux_tests']==79
for name,h in p['source_hashes'].items():assert hashlib.sha256((runtime/'T-HLD'/name).read_bytes()).hexdigest()==h
receipt=dict(root=str(r),purpose='User-authorized paired first-decision replay; archived outputs only; no tool execution',
 model_requests_planned=12,task_pairs=6,queue_created=False,benchmark_resumed=False,staging_model_calls=0,
 model='deepseek-flash',provider='taotoken',api='anthropic-messages',temperature=0,thinking=False,
 context=128000,max_output=16384,request_timeout_seconds=180,total_cost_limit_microcny=8000000,
 package_sha256=EXPECTED,runtime_source_hashes=p['source_hashes'])
(r/'READY.json').write_text(json.dumps(receipt,indent=2));print(json.dumps(receipt))
'''
source='EXPECTED='+repr(digest)+'\n'+code
cmd='python3 -c "import base64;exec(base64.b64decode(\''+base64.b64encode(source.encode()).decode()+'\'))"'
p=subprocess.run(['ssh','-T','-o','BatchMode=yes','surf3-new',cmd],input=data,capture_output=True,timeout=120)
if p.returncode:raise RuntimeError(p.stderr.decode(errors='replace')[-1500:])
receipt=json.loads(p.stdout);(R/'LIVE-REPLAY-READY.json').write_text(json.dumps(receipt,indent=2))
print(json.dumps({k:v for k,v in receipt.items() if k!='runtime_source_hashes'}))
