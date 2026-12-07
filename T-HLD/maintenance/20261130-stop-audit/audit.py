from pathlib import Path
import base64,collections,json,subprocess
code=r'''
from pathlib import Path
import collections,hashlib,json
out=[]
for name in ['t-hld-correctness15-20261130','t-hld-retest2-no-request-cap-20261130']:
 r=Path('/mnt/data3/surf3')/name
 for state in sorted((r/'state').glob('*.json')):
  s=json.loads(state.read_text());task=s['task'];dirs=list((r/'jobs'/('thld-'+task)).glob('*/agent/thld'))
  if not dirs:out.append(dict(root=name,task=task,state=s,model_started=False));continue
  d=dirs[0];result=json.loads((d/'result.json').read_text()) if (d/'result.json').exists() else {}
  events=[];requests=[];calls=[];hashes={}
  for file,dest in [('events.jsonl',events),('requests.jsonl',requests)]:
   if (d/file).exists():
    hashes[file]=hashlib.sha256((d/file).read_bytes()).hexdigest()
    for line in (d/file).read_text().splitlines():
     try:dest.append(json.loads(line))
     except:pass
  for p in (d/'sessions').rglob('session.v4.jsonl'):
   hashes['session']=hashlib.sha256(p.read_bytes()).hexdigest()
   for line in p.read_text().splitlines():
    try:e=json.loads(line)
    except:continue
    if e.get('type')=='assistant/message':
     for b in e.get('data',{}).get('message',{}).get('content',[]):
      if b.get('type')=='tool-call':
       try:a=json.loads(b.get('arguments','{}'))
       except:a={}
       calls.append(dict(tool=b.get('name'),command=a.get('command','')))
  cmds=[c['command'] for c in calls if c['command']];counts=collections.Counter(cmds)
  aux=[e for e in events if e.get('type') in ['role_result','submission','verification_requested','advisory_unavailable','route_switched']]
  out.append(dict(root=name,task=task,state=s,model_started=True,method_status=result.get('status'),reason=result.get('stopReason'),usage=result.get('usage'),
   requests_reserved=sum(e.get('event')=='reserved' for e in requests),command_count=len(cmds),unique_commands=len(counts),
   top_repeats=[dict(count=n,command=c[:700]) for c,n in counts.most_common(3)],tool_counts=dict(collections.Counter(c['tool'] for c in calls)),
   roles=aux,hashes=hashes))
print(json.dumps(out))
'''
cmd='python3 -c "import base64;exec(base64.b64decode(\''+base64.b64encode(code.encode()).decode()+'\'))"'
r=subprocess.run(['ssh','-T','surf3-new',cmd],capture_output=True,text=True,timeout=120)
if r.returncode:raise RuntimeError(r.stderr)
rows=json.loads(r.stdout);Path(__file__).with_name('new-trajectories.json').write_text(json.dumps(rows,indent=2))
print(json.dumps(dict(records=len(rows),model_runs=sum(x['model_started'] for x in rows),rows=[{k:x.get(k) for k in ['root','task','method_status','reason','command_count','unique_commands','requests_reserved']} for x in rows])))
