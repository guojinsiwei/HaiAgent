import json,sys
from pathlib import Path
B=Path(__file__).resolve().parent
R=B.parent/'motivation-classics-20261220/retrieval'
sys.path.insert(0,str(R))
import retrieval as r
r.ROOT=B/'retrieval'
r.ROOT.mkdir(exist_ok=True)
r.TASKS=B/'goals.json'
g=json.loads(r.TASKS.read_bytes())
if not (r.ROOT/'metadata.json').exists():r.build(g)
r.verify(g)
meta=json.loads((r.ROOT/'metadata.json').read_bytes())
d={}
for t,l in meta['rankings'].items():
 pool='appworld:' if t.startswith('appworld:')else 'swegym:'
 d[t]=next(x for x in l if x['source'].startswith(pool))
print(len(g),len(d),set(x['source'] for x in d.values()))
(B/'index.json').write_text(json.dumps(dict(pairs=d,goals=g,model=meta['model']),ensure_ascii=True))
