from pathlib import Path
import json
b=Path('/data/share/lizh639')
for name,pattern in [('frozen-baselines-20261109','cases/osworld_verified/*/*/result.json'),('adas-gui-live-20261109','runs/osworld_verified/**/search-result.json'),('aflow-gui-live-20261110','**/search-result.json')]:
 r=b/name;ps=list(r.glob(pattern));print('ROOT',name,'count',len(ps))
 for p in ps[:2]:
  print('SAMPLE',str(p),p.read_text()[:10000]);print('FILES',[x.name for x in p.parent.iterdir()]);print('LEDGERS',[str(x) for x in p.parent.rglob('cost-ledger.jsonl')][:8])
