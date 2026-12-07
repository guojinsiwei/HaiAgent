from pathlib import Path
import json,time
r=Path('/data/share/lizh639/sage-evolution-diagnostic-20261125')
for a in ['v4','v5','v6']:
 for p in (r/a/'validation').glob('*/*/events.jsonl'):
  e=[json.loads(x) for x in p.read_text().splitlines()]
  print(a,p.parent.parent.name,'events',len(e),'requests',sum(x['event']=='request' for x in e),'GUI',sum(x['event']=='gui_receipt' for x in e),'last',str(e[-1])[:350])
  for n in ['result.json','grade.json']:
   q=p.parent/n
   if q.exists():
    x=json.loads(q.read_text());print(n,{k:x.get(k) for k in ['status','score','cleaned','project_calls','project_tokens','wz7_cleanup_verified']})
b=Path('/data/share/lizh639/sage-frozen-extension30-20261125')
rows=[json.loads(l) for l in (b/'billing.jsonl').read_text().splitlines()]
s=[x for x in rows if x.get('category','').startswith(('v4.','v5.','v6.'))]
print('diagnostic billing',len(s), 'categories',sorted(set(x['category'] for x in s)))
print('statuses', {s:sum(x['status']==s for x in s) for s in []})
