from pathlib import Path
import json,sys,struct,base64,math,hashlib
B=Path(__file__).resolve().parent
R=B.parent/'motivation-classics-20261220/retrieval'
sys.path.insert(0,str(R))
import retrieval as r
r.ROOT=B/'retrieval'
r.ROOT.mkdir(exist_ok=True)
r.TASKS=B/'goals.json'
goals=json.loads(r.TASKS.read_bytes())
src=(B.parent/'mixed-fork-relay-75-20261224/bank_index.json').read_bytes()
assert r.sha(src)=='f96723f2d0f58234ceb7e7473caa14e64d271a397e6528bc737ec328448a1086'
idx=json.loads(src)
buf=base64.b64decode(idx['vectors'])
assert r.sha(buf)==idx['metadata']['vectors_sha256']
def vec(raw,i):return struct.unpack_from('<384f',raw,i*1536)
sources={e['task']:vec(buf,i)for i,e in enumerate(idx['entries'])if e['task'] in ('0de03ea_1','f323bae_2') and e['role']=='source'}
assert len(sources)==2
r.build(goals)
data=(r.ROOT/'vectors.f32').read_bytes()
out={}
for i,e in enumerate(goals):
 v=vec(data,i)
 def cos(u):
  dot=lambda a,b:math.fsum(x*y for x,y in zip(a,b))
  return dot(u,v)/math.sqrt(dot(u,u)*dot(v,v))
 scores={s:cos(u) for s,u in sources.items()}
 out[e['task']]=dict(goal=r.sha(e['goal'].encode()),scores=scores,source=min(scores,key=lambda s:(-scores[s],s)),encoder=r.MODEL,revision=r.REV,weights=r.FILES['model.onnx'])
print({k:v['source'] for k,v in out.items()})
(B/'match.json').write_bytes(json.dumps(out,sort_keys=True).encode())
