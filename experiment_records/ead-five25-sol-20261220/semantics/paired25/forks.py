"""Read existing 2x2 proposals, no generation or tool execution."""
from pathlib import Path
import json,collections,re
root=Path('delta01/confirmed/proposals')
def read(f):return json.loads(f.read_bytes())
ds=read(root/'design.json')
arms=ds['spec']['arms']
states={(s['task'],s['index']):s['digest'] for s in ds['spec']['states']}
data=[];versions=collections.Counter();histories={}
for t,i,b in ds['spec']['jobs']:
    d=root/t/str(i)/str(b)
    if not (d/'done.json').is_file():continue
    done=read(d/'done.json')
    # Design hashes full state (including structured steps). The per-draw digest only hashes history.
    assert done['plan']==ds['id'] and (t,i) in states
    assert done['history_sha']==histories.setdefault((t,i),done['history_sha'])
    for a in arms:
        v=read(d/a/'choice.json')
        assert v['arm']==a and v['history_sha']==done['history_sha'] and v['plan']==ds['id']
        assert not re.search(r'sk-[a-zA-Z0-9_-]{15,}',v['command'])
        data.append({k:v[k] for k in ['task','index','draw','history_sha','blind','command','arm','T','native','accepted']})
for f in root.rglob('calls.jsonl'):
    for raw in f.read_bytes().splitlines():
        v=json.loads(raw)
        if v['event']=='ok':
            versions[tuple(v.get(k) for k in ['role','provider','endpoint','model_requested','model_returned','version','system_fingerprint'])]+=1
print(json.dumps(dict(id=ds['id'],arms=arms,versions=[[list(k),v]for k,v in versions.items()],rows=data),ensure_ascii=True))
