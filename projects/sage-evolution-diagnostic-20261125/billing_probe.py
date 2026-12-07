from pathlib import Path
import json
b=Path('/data/share/lizh639/sage-frozen-extension30-20261125')
p=b/'billing.jsonl'
rows=[json.loads(l) for l in p.read_text().splitlines()]
selected=[r for r in rows if 'sage-evolution-diagnostic-20261125' in str(r.get('category',''))]
print('billing keys',list(rows[-1]) if rows else [])
print('diagnostic records',len(selected))
for r in selected[:3]: print({k:v for k,v in r.items() if k in ['event','category','role','input_tokens','output_tokens','tokens','status','id','usage']})
