"""Read-only on example-host. Keep outcome metadata separate from actions used in blind review."""
from pathlib import Path as P
import json,sys,gzip,hashlib,collections
read=lambda p:json.loads(p.read_bytes())
plan=read(P("design.json"))
assert plan['id']=='2d5271c245ab379230e483e28c6fe1746a187f5b4160164d1a88fef446b038f5'
def events(p):
 for line in p.open('rb'):
  if line.endswith(b'\n'):yield json.loads(line)
with gzip.GzipFile(fileobj=sys.stdout.buffer,mode='wb',compresslevel=3) as f:
 def send(x): f.write(json.dumps(x,ensure_ascii=False).encode()+b'\n')
 for pt in plan['points']:
  key=pt['id']; task=pt['task'].split('-')[-1]
  pre=[]
  for x in events(P('..')/pt['source']):
   if x['type']=='tool':
    pre.append((x['index'],x['command'],x['output']))
    if x['index']==pt['cut']:break
  send(dict(task=task,pre=pre))
  for batch,base,design in [('new',P('.'),plan)]:
   for n in range(10):
    for a in plan['arms']:
     ds=sorted((base/'runs'/key/str(n)/a).glob('attempt-*'))
     if not ds:continue
     assert sum((at/'official.json').exists() for at in ds)<=1
     d=ds[-1]
     if not (d/'official.json').exists():continue
     s=read(d/'solved.json')
     assert not s['offline'] and s['plan']==design['id'] and [s[k] for k in ['point','repeat','arm']]==[key,n,a]
     assert [s[k] for k in ['image','tmp','git','history','base_patch']]==[pt[k] for k in ['image','tmp','git','history_hash','patch']]
     assert hashlib.sha256((d/'workspace.diff').read_bytes()).hexdigest()==s['patch_sha']
     step=0;calls={};out={}
     for e in events(d/'audit/dsh.jsonl'):
      if e.get('phase')=='step_start':step=e['step']
      if e['type']=='tool_call':
       inp=e['input']
       if type(inp)==dict:inp={k:v for k,v in inp.items() if k!='description'}
       assert e['callId'] not in calls
       calls[e['callId']]=[step,e['tool'],inp]
      if e['type']=='tool_result':out[e['callId']]=[e['status'],str(e.get('result',''))]
     ev=[v+out[c] for c,v in calls.items() if c in out]
     physical=[r for r in events(d/'physical.jsonl') if r['event']=='ok' and r['role'] in ('solver','agent','main','chat','default','completion')]
     expected=[t for r in physical for t in r.get('toolnames',[])]
     actual=[v[1]for v in calls.values()]
     last=physical[-1] if physical else {}
     native=[e for e in events(d/'audit/dsh.jsonl')if e['type']=='final' or e.get('phase')=='turn_end']
     meta=dict(arm=a,n=n,task=task,attempt=len(ds),status=s['status'],exit=s['exit'],limit=s['limit'],changed=s['changed'],
         final=next((e['text'][-550:]for e in reversed(native)if e['type']=='final'),'') if a=='high' else '',
         native=next((e['reason'].get('kind')for e in reversed(native)if e.get('phase')=='turn_end'),None),
         scored=read(d/'official.json')['score'],toolmatch=collections.Counter(expected)==collections.Counter(actual),expected=len(expected),actual=len(actual),
         end=last.get('finish_reason'),endtools=last.get('toolnames'),tokens=read(d/'meter.json')['tokens'])
     send(dict(meta=meta,task=task,batch=batch,n=n,a=a,obs=s['observations'],path=str(d),turns=s['turns'],ev=ev,missing=len(calls)-len(ev)))
