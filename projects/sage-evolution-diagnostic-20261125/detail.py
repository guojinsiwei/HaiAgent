from pathlib import Path
import json
b=Path('/data/share/lizh639/sage-evolution-diagnostic-20261125')
for arm in ['v4','v5','v6']:
 r=b/arm
 for n in ['preproposal.json','preproposal.log','diagnostic-status.json']:
  p=r/n
  if p.exists():print(arm,n,p.read_text()[-1500:])
 for p in (r/'validation').glob('*/*/events.jsonl'):
  rows=[json.loads(l) for l in p.read_text().splitlines()]
  print(arm,str(p),len(rows),[(e.get('event'),e.get('role')) for e in rows[-3:]])
 p=r/'search'/arm/'round-00'/'proposal.json'
 if p.exists():
  d=json.loads(p.read_text());print(arm,'hypothesis',d.get('hypothesis',d.get('reason')))
  if arm=='v6':print('procedures',json.dumps(d['workflow']['procedures']))
