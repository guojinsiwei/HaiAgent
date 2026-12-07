"""Read-only historical version audit on the original experiment server."""
from pathlib import Path
import base64,json,subprocess
code=r'''
from pathlib import Path
import json
home=Path('/mnt/sdb/home/lizh639')
roots=['tb2-hld-v8-v91-paired20-20261023','tb2-hld-v9-failed8-20261022','v9-efficiency-audit-20261023']
out={}
for name in roots:
 root=home/name;entry={'files':[p.name for p in root.iterdir() if p.is_file()]};out[name]=entry
 for filename in ['health.json','protocol.json','ready.json','summary.json','report.json']:
  path=root/filename
  if not path.exists():continue
  data=json.loads(path.read_text())
  if filename=='health.json':
   entry[filename]={'keys':list(data),'state':data.get('state'),'summary':data.get('summary'),'updated_utc':data.get('updated_utc'),'rows':[{'task':r.get('task'),'arm':r.get('arm'),'job':r.get('job'),'state':r.get('state'),'reward':r.get('result',{}).get('reward'),'usage':r.get('result',{}).get('usage'),'reason':r.get('result',{}).get('reason')} for r in data.get('rows',[])]}
  else:entry[filename]=data
print(json.dumps(out))
'''
cmd="python3 -c \"import base64;exec(base64.b64decode('"+base64.b64encode(code.encode()).decode()+"'))\""
r=subprocess.run(['ssh','-T','-o','BatchMode=yes','-o','ConnectTimeout=12','-i','C:/Users/54177/.ssh/cubestudio_notebook','lizh639@172.16.108.236',cmd],capture_output=True,text=True,timeout=90)
if r.returncode:raise RuntimeError(r.stderr[-1000:])
out=json.loads(r.stdout)
path=Path(__file__).resolve().parents[1]/'verification/server-v9-audit.json'
path.write_text(json.dumps(out,indent=2),encoding='utf-8')
for name,e in out.items():
 print(name)
 for file in ['protocol.json','health.json']:
  data=e.get(file,{})
  if file=='health.json':print(json.dumps({k:v for k,v in data.items() if k!='rows'}))
  else:print(json.dumps(data))
 print('files',json.dumps(e['files']))
