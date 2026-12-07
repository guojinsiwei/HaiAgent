"""Read-only server inventory of LongCLI/TB2 comparison versions."""
from pathlib import Path
import base64,json,subprocess
code=r'''
from pathlib import Path
import json,hashlib
home=Path('/mnt/sdb/home/lizh639');out=[]
for root in sorted(home.iterdir()):
 if not root.is_dir() or not any(s in root.name.lower() for s in ['longcli','tb2','taco']):continue
 row={'root':root.name}
 for name in ['protocol.json','experiment.json','ready.json','summary.json','health.json']:
  p=root/name
  if not p.exists():continue
  try:d=json.loads(p.read_text())
  except Exception:continue
  if not isinstance(d,dict):continue
  allowed=['arms','algorithm','method','version','hld_version','source','hld_source','recuris_source','taco_source','summary','state','status','model','paid_attempts_per_arm_task','source_by_arm','historical_comparison','experiment']
  row[name]={k:d[k] for k in allowed if k in d and not (k=='summary' and len(str(d[k]))>5000)}
 for name in ['algorithm-source-lock.json','source-lock.json']:
  p=root/name
  if p.exists():
   try:d=json.loads(p.read_text());row[name]={k:v for k,v in d.items() if 'full-integration' in k or 'efficiency' in k or 'public-contract' in k}
   except Exception:pass
 versions=[]
 for pattern in ['bundle/*/package.json','runtime/*/package.json','candidate/package.json']:
  for p in root.glob(pattern):
   try:d=json.loads(p.read_text())
   except Exception:continue
   f=p.parent/'src/full-integration.mjs';versions.append({'path':str(p.relative_to(root)),'version':d.get('version'),'sha256':hashlib.sha256(f.read_bytes()).hexdigest() if f.exists() else None})
 if versions:row['versions']=versions
 out.append(row)
print(json.dumps(out))
'''
cmd="python3 -c \"import base64;exec(base64.b64decode('"+base64.b64encode(code.encode()).decode()+"'))\""
r=subprocess.run(['ssh','-T','-o','BatchMode=yes','-i','C:/Users/54177/.ssh/cubestudio_notebook','lizh639@172.16.108.236',cmd],capture_output=True,text=True,timeout=90)
if r.returncode:raise RuntimeError(r.stderr[-1500:])
rows=json.loads(r.stdout);(Path(__file__).resolve().parents[1]/'verification/comparison-lineage.json').write_text(json.dumps(rows,indent=2),encoding='utf-8')
for row in rows:
 if 'hld' in row['root'] or 'taco' in row['root'] or any('taco' in str(row.get(k,{})).lower() for k in ['protocol.json','experiment.json']):print(json.dumps(row))
