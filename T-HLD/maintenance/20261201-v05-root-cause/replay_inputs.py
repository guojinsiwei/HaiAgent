"""Export original task and assistant text only; read-only, no model calls."""
from pathlib import Path
import base64,gzip,json,shlex,subprocess
R=Path(__file__).resolve().parent
roots=['/mnt/data3/surf3/t-hld-v05-matched15-20261201','/mnt/data3/surf3/t-hld-v05-extra15-20261201']
code=r'''
from pathlib import Path
import base64,gzip,hashlib,json,re
def clean(s):
 s=re.sub(r'(?im)^([^\n=]*(?:KEY|TOKEN|SECRET|PASSWORD)[^\n=]*=)[^\n]+',r'\1[redacted]',s)
 s=re.sub(r'(?i)(Bearer\s+)[A-Za-z0-9._-]+',r'\1[redacted]',s)
 return re.sub(r'\bsk-[A-Za-z0-9_-]{16,}','[redacted]',s)
out=[]
for root in ROOTS:
 for d in Path(root).glob('jobs/thld-*/*/agent/thld'):
  task=d.parents[1].parent.name.removeprefix('thld-');run=json.loads((d/'run.json').read_text())
  p=next((d/'sessions').rglob('session.v4.jsonl'));events=[json.loads(s) for s in p.read_text().splitlines() if s.strip()]
  notes={}
  for e in events:
   if e.get('type')!='assistant/message':continue
   content=e.get('data',{}).get('message',{}).get('content',[])
   text='\n'.join(b.get('text','') for b in content if b.get('type')=='text')
   for b in content:
    if b.get('type')=='tool-call':notes[b['id']]=clean(text)
  roles=[json.loads(s) for s in (d/'events.jsonl').read_text().splitlines() if s.strip()]
  schemas=next(e['data']['header'].get('tools',[]) for e in events if e.get('type')=='request/header')
  out.append(dict(task=task,originalTask=clean(run['task']),notes=notes,tools=schemas,runtimeFacts=run.get('runtimeFacts',[]),
   roles=[dict(role=e['role'],text=clean(e['text'])) for e in roles if e.get('type')=='role_reply'],
   session_sha256=hashlib.sha256(p.read_bytes()).hexdigest()))
print(base64.b64encode(gzip.compress(json.dumps(out).encode())).decode())
'''
args=['docker','run','--rm','--network','none','--entrypoint','python3']
for root in roots:args+=['--mount',f'type=bind,src={root},dst={root},readonly']
args+=['alexgshaw/qemu-alpine-ssh:20251031','-c','ROOTS='+repr(roots)+'\n'+code]
p=subprocess.run(['ssh','-T','-o','BatchMode=yes','surf3-new',shlex.join(args)],capture_output=True,timeout=120)
if p.returncode:raise RuntimeError(p.stderr.decode(errors='replace')[-1000:])
data=json.loads(gzip.decompress(base64.b64decode(p.stdout)))
assert len(data)==29 and all(r['originalTask'] for r in data)
(R/'replay-inputs.json').write_text(json.dumps(data,ensure_ascii=False),encoding='utf-8')
print(json.dumps(dict(tasks=len(data),notes=sum(len(r['notes']) for r in data),role_replies=sum(len(r['roles']) for r in data))))
