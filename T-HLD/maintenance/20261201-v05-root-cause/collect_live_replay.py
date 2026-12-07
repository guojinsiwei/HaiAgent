"""Collect the settled decision analysis; no provider calls or task dispatch."""
from pathlib import Path
import base64,gzip,json,subprocess,sys
R=Path(__file__).resolve().parent;P=R.parents[1]
dna='--dna' in sys.argv
code=r'''
from pathlib import Path
import base64,gzip,json
r=Path(REMOTE)
out={n:(r/n).read_text() for n in ['report.json','decisions.json','requests.jsonl']}
print(base64.b64encode(gzip.compress(json.dumps(out).encode())).decode())
'''
code='REMOTE='+repr('/mnt/data3/surf3/t-hld-loop-replay-20261201/'+('dna-repair/live' if dna else 'live'))+'\n'+code
cmd='python3 -c "import base64;exec(base64.b64decode(\''+base64.b64encode(code.encode()).decode()+'\'))"'
p=subprocess.run(['ssh','-T','-o','BatchMode=yes','surf3-new',cmd],capture_output=True,timeout=60)
if p.returncode:raise RuntimeError(p.stderr.decode(errors='replace')[-1000:])
files=json.loads(gzip.decompress(base64.b64decode(p.stdout)))
out=P/('verification/loop-replay-live-dna-repair-20261201' if dna else 'verification/loop-replay-live-20261201');out.mkdir()
for name,text in files.items():(out/name).write_text(text,encoding='utf-8')
report=json.loads(files['report.json']);print(json.dumps({k:v for k,v in report.items() if k not in ['model','limits','rows']}))
