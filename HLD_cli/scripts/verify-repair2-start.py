"""Read-only capacity/startup evidence for the exact repair2 campaign."""
from pathlib import Path
import base64,json,subprocess
out=Path(__file__).resolve().parents[1]/'verification/v7-repair2-20261202'
remote=r'''
from pathlib import Path
import json,shutil,os,datetime
root=Path('/mnt/sdb/home/lizh639/tb2-hld-v7-repair2-paired5-20261202')
result={'observed_utc':datetime.datetime.now(datetime.timezone.utc).isoformat(),'root':str(root),'exists':root.exists(),'capacity':{'disk':dict(zip(['total','used','free'],shutil.disk_usage(root.parent))),'load':os.getloadavg()}}
if root.exists():
 def read(p):return json.loads(p.read_text())
 health=read(root/'health.json') if (root/'health.json').exists() else {}
 result.update(state=health.get('state'),summary=health.get('summary'),active=health.get('active'),rows=[],supervisor=health.get('supervisor_identity'))
 pid=health.get('pid')
 if pid and Path(f'/proc/{pid}/cmdline').exists():
  result['supervisor_argv']=Path(f'/proc/{pid}/cmdline').read_bytes().replace(b'\0',b' ').decode()
  result['supervisor_start']=Path(f'/proc/{pid}/stat').read_text().rsplit(')',1)[1].split()[19]
 for r in health.get('rows',[]):
  row={k:r.get(k) for k in ['arm','task','job','state','preflight_ok']}
  row['result']=r.get('result')
  live=list((root/'jobs'/r['job']).glob('*/agent/live'))
  if live:
   d=live[0];row['live']=str(d)
   for name in ['algorithm-identity.json','shared-state.json','agent-exit.json']:
    if (d/name).exists():row[name]=read(d/name)
   events=[]
   if (d/'shared.jsonl').exists():
    for line in (d/'shared.jsonl').read_text(errors='replace').splitlines():
     try:events.append(json.loads(line))
     except ValueError:pass
   row['completed_model_responses']=sum(e.get('event')=='request_end' and e.get('completed') is True and isinstance(e.get('usage'),dict) for e in events)
   row['budget_ready']=[e for e in events if e.get('event')=='budget_ready']
  result['rows'].append(row)
 result['acceptance_gates']=read(root/'acceptance-gates.json')
 result['experiment']=read(root/'experiment.json')
 result['protocol']=read(root/'protocol.json')
print(json.dumps(result))
'''
cmd='python3 -c "import base64;exec(base64.b64decode(\''+base64.b64encode(remote.encode()).decode()+'\'))"'
r=subprocess.run(['ssh','-T','-o','BatchMode=yes','-o','ConnectTimeout=12','-i','C:/Users/54177/.ssh/cubestudio_notebook','lizh639@172.16.108.236',cmd],capture_output=True,text=True,timeout=45)
r.check_returncode();data=json.loads(r.stdout)
(out/'START-VERIFY.json').write_text(json.dumps(data,indent=2),encoding='utf-8')
brief={k:data.get(k) for k in ['observed_utc','exists','capacity','state','summary','active','supervisor','supervisor_argv','supervisor_start']}
brief['rows']=[{k:r.get(k) for k in ['arm','task','state','preflight_ok','completed_model_responses','algorithm-identity.json','budget_ready','result']} for r in data.get('rows',[])]
print(json.dumps(brief))
