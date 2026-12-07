from pathlib import Path
import base64,json,subprocess
R=Path(__file__).resolve().parent
CODE=r'''
from pathlib import Path
import json,time,collections
r=Path('/mnt/data3/surf3/thld-repair5-20261130/attempt-003');rows=[]
for spec in json.loads((r/'ready.json').read_text())['tasks']:
 task=spec['task'];p=r/'state'/f'{task}.json';d=json.loads(p.read_text()) if p.exists() else {'task':task,'phase':'pending'}
 roots=list((r/'jobs'/('thld-'+task)).glob('*/agent/thld'));a=roots[0] if roots else None
 records=[];events=[]
 if a and (a/'requests.jsonl').exists():
  for l in (a/'requests.jsonl').read_text().splitlines():
   try:
    x=json.loads(l)
    if x.get('event')=='settled':records.append(x)
   except ValueError:pass
 if a and (a/'events.jsonl').exists():
  for l in (a/'events.jsonl').read_text().splitlines():
   try:events.append(json.loads(l))
   except ValueError:pass
 usage={k:sum(x.get('usage',{}).get(k,0) for x in records) for k in ['inputTokens','outputTokens','cacheReadTokens','cacheWriteTokens']}
 d.update(responses=len(records),tokens=sum(usage.values()),usage=usage,roles=dict(collections.Counter(x.get('role') for x in records)),switches=sum(e['type']=='route_switched' for e in events),protocol_errors=sum(e['type']=='protocol_error' for e in events))
 if a and (a/'result.json').exists():
  result=json.loads((a/'result.json').read_text());d['agent_status']=result.get('status');d['agent_error']=result.get('error');d['ledger']={k:v for k,v in result['usage'].items() if k!='records'}
 rows.append(d)
print(json.dumps({'time':time.time(),'finished':(r/'finished.json').exists(),'full_stopped':Path('/mnt/data3/surf3/thld-tb2-full89-20261127/USER-STOP').exists(),'rows':rows}))
'''
b=base64.b64encode(CODE.encode()).decode()
raw=subprocess.check_output(['ssh','-o','BatchMode=yes','-o','ConnectTimeout=15','surf3-new','python3 -c "import base64;exec(base64.b64decode(\''+b+'\'))"'],timeout=60)
data=json.loads(raw);(R/'LATEST.json').write_text(json.dumps(data,indent=2))
for d in data['rows']:print(d['task'],d['phase'],d.get('reward'),d['responses'],d['roles'],d.get('agent_error',d.get('engineering_failure','')))
print('finished',data['finished'],'full_stopped',data['full_stopped'])
