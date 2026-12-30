from pathlib import Path as P
import json
D=P('/EXAMPLE_WORKSPACE/motivation-classics-20261220/tb-app-fork-20261225')
rd=lambda f:json.loads(f.read_bytes())
plan=rd(D/'design.json');v=rd(D/'verified.json')
def score(f):
 g=rd(f);z=g.get('tests')
 if not z:return [g['pass_count'],g['total_count']]
 return [z['passed'],z['passed']+z['failed']+z['other']+z['pending']+z['skipped']]
out={}
for p in plan['points']:
 t=p['task'];a=[score(P(v['folder'])/t/m/'audit/official.json') for m in plan['arms']]
 out[t]=dict(base=a,final={})
 for f in D.glob('runs/'+p['id']+'/*/*/*/official.json'):
  g=rd(f);out[t]['final'][str(g['repeat'])+g['arm']]=score(f.parent/'audit/official.json')
print(json.dumps(out))
