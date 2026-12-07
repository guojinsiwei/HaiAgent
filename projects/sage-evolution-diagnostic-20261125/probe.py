from pathlib import Path
import json
r=Path('/data/share/lizh639/sage-evolution-diagnostic-20261125')
for a in ['v4','v5','v6']:
 print(a)
 for n in ['diagnostic-status.json','candidate-roundtrip.json']:
  p=r/a/n
  if p.exists():print(n,p.read_text())
 for p in (r/a/'search').glob('*/round-*/proposal.log'):
  print(str(p),p.read_text()[-2500:])
 p=r/(a+'.log')
 if p.exists(): print(p.read_text()[-2500:])
