from pathlib import Path
import json,collections,time
base=Path('/data/share/lizh639')
def read(p):
 try:return json.loads(p.read_text())
 except:return {}
def lines(p):
 if not p.exists():return []
 out=[]
 for s in p.read_text().splitlines():
  try:out.append(json.loads(s))
  except:pass
 return out
roots=['zh-b-fullgraph-reset-20261112/B/osworld_verified','zh-fullgraph-paired-20261111/B/osworld_verified','zh-no-memory-batch-20261110/osworld_verified']
for name in roots:
 r=base/name;p=read(r/'progress.json');print('PROGRESS',name,json.dumps({k:p.get(k) for k in ['at','state','phase','valid','successes','blocked']}))
 rows=[]; roles=collections.defaultdict(collections.Counter)
 for ep in (r/'cases').glob('*/*/episode'):
  result=read(ep/'result.json');ledger=lines(ep/'cost-ledger.jsonl');settled=[x for x in ledger if x.get('event')=='settled' or x.get('status')=='settled']
  if not rows and ledger:print('LEDGER_SCHEMA',json.dumps([{k:v for k,v in x.items() if k not in ['response','payload','messages','raw_response']} for x in ledger[:2]]))
  pt=sum(x.get('usage',{}).get('prompt_tokens',0) for x in settled);ct=sum(x.get('usage',{}).get('completion_tokens',0) for x in settled)
  for x in settled:
   role=x.get('role','unknown');roles[role]['input']+=x.get('usage',{}).get('prompt_tokens',0);roles[role]['output']+=x.get('usage',{}).get('completion_tokens',0);roles[role]['calls']+=1
  rows.append({'task':ep.parent.name,'phase':ep.parent.parent.name,'result':result,'input':pt,'output':ct,'settled_calls':len(settled)})
 print('ROWS',name,json.dumps(rows));print('ROLES',name,json.dumps(roles))
 extra=[]
 for f in r.rglob('cost-ledger.jsonl'):
  if 'cases' in f.relative_to(r).parts:continue
  ls=lines(f);s=[x for x in ls if x.get('event')=='settled' or x.get('status')=='settled']
  extra.append({'path':str(f.relative_to(r)),'input':sum(x.get('usage',{}).get('prompt_tokens',0) for x in s),'output':sum(x.get('usage',{}).get('completion_tokens',0) for x in s),'calls':len(s)})
 print('LEARNING',name,json.dumps(extra))
