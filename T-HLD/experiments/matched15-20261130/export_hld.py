from pathlib import Path
import base64,json,subprocess
code=r'''
from pathlib import Path
import json,hashlib
b=Path('/mnt/sdb/home/lizh639/tb2-hld-recuris50-20261020');rows=[]
for p in (b/'jobs').glob('*hld*/*/result.json'):
 try:
  d=json.loads(p.read_text());u=p.parent/'agent/live/shared-state.json'
  rows.append(dict(job=p.parent.parent.name,trial=str(p.parent),reward=d.get('verifier_result',{}).get('rewards'),exception=d.get('exception_info'),usage=json.loads(u.read_text()),result_sha256=hashlib.sha256(p.read_bytes()).hexdigest()))
 except Exception:pass
print(json.dumps(rows))
'''
cmd='python3 -c "import base64;exec(base64.b64decode(\''+base64.b64encode(code.encode()).decode()+'\'))"'
r=subprocess.run(['ssh','-T','-o','BatchMode=yes','-i','C:/Users/54177/.ssh/cubestudio_notebook','lizh639@172.16.108.236',cmd],capture_output=True,text=True,timeout=60)
if r.returncode:raise RuntimeError(r.stderr)
rows=json.loads(r.stdout);assert len(rows)>=15
(Path(__file__).parent/'hld-original50.json').write_text(json.dumps(rows,indent=2))
print(json.dumps(dict(records=len(rows))))
