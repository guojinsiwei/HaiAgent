"""Read-only terminal diagnostics, without full prompts or secret material."""
import base64,json,subprocess
code=r'''
from pathlib import Path
import json
home=Path('/mnt/sdb/home/lizh639');out=[]
for name in ['tb2-hld-v8-random5-20261201-r1','tb2-hld-v8-extra3-20261201']:
 root=home/name;h=json.loads((root/'health.json').read_text())
 for r in h['rows']:
  if r['state']!='engineering_failure':continue
  result=r.get('result',{});trial=Path(result.get('trial','/nonexistent'))
  row={'task':r['task'],'job':r['job'],'result':{k:result.get(k) for k in ['reason','exception_type','solver_exit','timed_out','budget_exhausted','provider','budget_stop','http_status_counts','collection_failures']}}
  native=trial/'result.json'
  if native.exists():
   data=json.loads(native.read_text());e=data.get('exception_info')
   row['exception']={k:e.get(k) for k in ['exception_type','exception_message']} if isinstance(e,dict) else e
  for name2 in ['provider-state.json','limit-stop.json','agent-exit.json','budget-stop.json']:
   p=trial/'agent/live'/name2
   if p.exists():row[name2]=json.loads(p.read_text())
  if not r.get('preflight_ok'):
   p=trial/'verifier/test-stdout.txt'
   if p.exists():row['preflight_tail']=p.read_text(errors='replace')[-1800:]
  out.append(row)
print(json.dumps(out))
'''
cmd="python3 -c \"import base64;exec(base64.b64decode('"+base64.b64encode(code.encode()).decode()+"'))\""
r=subprocess.run(['ssh','-T','-o','BatchMode=yes','-i','C:/Users/54177/.ssh/cubestudio_notebook','lizh639@172.16.108.236',cmd],capture_output=True,text=True,timeout=90)
if r.returncode:raise RuntimeError(r.stderr[-1000:])
print(r.stdout)
