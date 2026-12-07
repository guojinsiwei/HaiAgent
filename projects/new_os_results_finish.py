from pathlib import Path
import json,collections,datetime
b=Path('/mnt/data3/surf3/osworld-migration-20261112/home/osworld-v2-batch-20261111')
def read(p):
 try:return json.loads(p.read_text())
 except:return {}
print('TIME',datetime.datetime.now().astimezone().isoformat())
for m in ['vlaa_gui','agent_s3','adas','aflow']:
 r=b/'four-methods-20261112'/m
 ps=list(r.glob('cases/*/*/result.json'))+list(r.glob('runs/*/evaluations/*/*/*/*/*/result.json'))
 rows=[read(p) for p in ps];v=[x for x in rows if x.get('effective') is True];print('METHOD',m,json.dumps({'records':len(rows),'valid':len(v),'success':sum(x.get('score')==1 for x in v),'reason':collections.Counter(x.get('reason','unknown') for x in rows if x.get('effective') is False),'errors':collections.Counter(str(x.get('error'))[:150] for x in rows if x.get('effective') is False)}))
 for h in ['DISPATCH-HOLD.json','ADMISSION-HOLD.json']:
  if (r/h).exists():print('HOLD',m,json.dumps(read(r/h)))
