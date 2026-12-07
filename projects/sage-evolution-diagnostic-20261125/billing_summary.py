from pathlib import Path
import json
b=Path('/data/share/lizh639/sage-evolution-diagnostic-20261125')
r=Path('/data/share/lizh639/sage-frozen-extension30-20261125')
rows=[json.loads(x) for x in (r/'billing.jsonl').read_text().splitlines()]
for a in ['v4','v5','v6']:
 x=[x for x in rows if x.get('category','').startswith(a+'.'+a+'.')]
 print(a,{s:dict(records=sum(z['status']==s for z in x),tokens=sum(z.get('tokens',0) for z in x if z['status']==s)) for s in set(z['status'] for z in x)})
 for p in (b/a/'search').glob('*/round-*/proposal-reply.json'):
  v=json.loads(p.read_text());print('proposal',a,{k:v.get(k) for k in ['input_tokens','output_tokens','finish','model']})
