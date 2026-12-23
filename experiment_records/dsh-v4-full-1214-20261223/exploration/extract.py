"""Read-only on surf3. Extract the environment actions; no labels, model prose or scores."""
from pathlib import Path as P
import json,sys,gzip,hashlib,collections
read=lambda p:json.loads(p.read_bytes())
plan=read(P("design.json"))
prior=P("../dsh-v4-fork-1214-20261223")
old=read(prior/"design.json")
assert old['points']==plan['points'] and old['id']==plan['previous'] and old['cfg']==plan['cfg']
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
  for batch,base,design in [('old',prior,old),('new',P('.'),plan)]:
   for n in range(10):
    for a in plan['arms']:
     ds=sorted((base/'runs'/key/str(n)/a).glob('attempt-*'))
     if not ds:continue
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
      if e['type']=='tool_result':out[e['callId']]=[e['status'],e.get('result','')]
     ev=[v+out[c] for c,v in calls.items() if c in out]
     send(dict(task=task,batch=batch,n=n,a=a,obs=s['observations'],path=str(d),turns=s['turns'],ev=ev,missing=len(calls)-len(ev)))
