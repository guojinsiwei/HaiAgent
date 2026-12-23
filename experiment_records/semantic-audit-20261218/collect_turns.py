"""Extract request boundaries only. Never replay a logged command."""
import subprocess, json, gzip
from collect_tb import OUT, PROGRAM
pg=PROGRAM.split("  tools={")[0]+"""
  events_s=list(events(live/'shared.jsonl'))
  tally=Counter(e['event'] for e in events_s)
  schem={e['event']:list(e.keys()) for e in events_s}
  events_d=list(events(live/'dsh.jsonl'))
  dtally=Counter(e['type'] for e in events_d)
  dschem={e['type']:list(e.keys()) for e in events_d}
  run=[];i=0
  refs={e['callId']:e['number'] for e in events_s if e['event']=='tool'}
  for e in events_s:
   if e['event']=='tool_end':
    run.append(['tool_end',refs[e['callId']]])
   elif e['event']!='tool':
    run.append([e['event'],str(e.get('role',''))])
   else:
    run.append(['tool',e['number']])
  allrows.append(dict(method=label,task=task,hist=run))
  if label not in master:
   master[label]=[schem,tally,dschem,dtally]
sys.stdout.buffer.write(gzip.compress(json.dumps([master,allrows]).encode()))
"""
ssh=['ssh','-o','BatchMode=yes','-o','StrictHostKeyChecking=yes','-o','ConnectTimeout=12','-J','jumpServer','surf3-new','python3 -B -']
result=subprocess.run(ssh,input=pg.encode(),stdout=subprocess.PIPE,timeout=120,check=True)
data=json.loads(gzip.decompress(result.stdout))
assert len(data[1])==58
print(str(data[0])[:2500])
(OUT/'turns.json').write_text(json.dumps(data[1]),encoding='utf8')
from extra.collect_longcli import PROGRAM as prog2
script=prog2.split('    entries={}')[0]+"""
    if not ok:continue
    hist=[]
    for e in events(klog):
        if e['event']=='request_admitted':hist.append(['request',e['role']])
        if e['event']=='tool_admitted':hist.append(['tool',meter[e['callId']][0]])
    assert hist.count(['request','solver'])>1
    rows.append(dict(task=task,method='delta',hist=hist))
sys.stdout.buffer.write(gzip.compress(json.dumps(rows).encode()))
"""
extra=json.loads(gzip.decompress(subprocess.run(ssh,input=script.encode(),stdout=subprocess.PIPE,timeout=90,check=True).stdout))
assert len(extra)==3
(OUT.parent/'extra/turns.json').write_text(json.dumps(extra),encoding='utf8')
